from concurrent.futures import ThreadPoolExecutor
import uuid

from sqlalchemy import func, select

from app.models.operations import OfferStatus, RiderOffer, RiderProfile
from app.models.order import Order, PaymentStatus
from app.services import dispatch_service, location_service
from app.services.auth_service import register_user


def _make_actor(client, db_session, role: str) -> tuple[int, dict[str, str]]:
    email = f"{role}-{uuid.uuid4().hex}@example.com"
    user = register_user(db_session, email=email, password="Password123!", role=role)
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    ).json()["access_token"]
    return user.id, {"Authorization": f"Bearer {token}"}


def _create_ready_order(client, db_session, cust_headers, rest_id, rest_headers) -> int:
    res = client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"name": "Combo", "qty": 1, "unit_price": "200.00"}]},
        headers={**cust_headers, "Idempotency-Key": uuid.uuid4().hex},
    )
    order_id = res.json()["id"]
    order = db_session.get(Order, order_id)
    order.payment_status = PaymentStatus.PAID.value
    db_session.commit()
    client.post(f"/api/orders/{order_id}/status", json={"status": "ACCEPTED"}, headers=rest_headers)
    client.post(f"/api/orders/{order_id}/status", json={"status": "READY"}, headers=rest_headers)
    return order_id


def test_simultaneous_accept_requests_succeed_exactly_once(client, db_session):
    _, cust_headers = _make_actor(client, db_session, "customer")
    rest_id, rest_headers = _make_actor(client, db_session, "restaurant")
    rider_id, rider_headers = _make_actor(client, db_session, "rider")

    location_service.update_rider_location(rider_id, 28.6140, 77.2091)
    order_id = _create_ready_order(client, db_session, cust_headers, rest_id, rest_headers)
    dispatch_service.process_available(db_session, worker_id="race-worker")

    offer = db_session.scalar(select(RiderOffer).where(RiderOffer.order_id == order_id))
    assert offer is not None

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda _: client.post(
                    f"/api/riders/{rider_id}/offers/{offer.id}/accept",
                    headers=rider_headers,
                ),
                range(6),
            )
        )

    statuses = sorted(r.status_code for r in results)
    assert statuses == [200] + [409] * 5


def test_concurrent_dispatch_workers_no_duplicate_offers_or_capacity_violation(client, db_session):
    _, cust_headers = _make_actor(client, db_session, "customer")
    rest_id, rest_headers = _make_actor(client, db_session, "restaurant")

    rider_ids = []
    for i in range(3):
        rid, _ = _make_actor(client, db_session, "rider")
        profile = db_session.get(RiderProfile, rid)
        profile.capacity = 1
        db_session.commit()
        location_service.update_rider_location(rid, 28.6140 + i * 0.0005, 77.2090)
        rider_ids.append(rid)

    order_ids = [_create_ready_order(client, db_session, cust_headers, rest_id, rest_headers) for _ in range(4)]

    # Run 4 concurrent worker cycles against the same outbox
    def run_worker(idx: int):
        from app.database.session import get_session_factory
        # Use same test DB engine via db_session bind
        from sqlalchemy.orm import sessionmaker
        maker = sessionmaker(bind=db_session.get_bind(), autocommit=False, autoflush=False, expire_on_commit=False)
        with maker() as s:
            return dispatch_service.process_available(s, worker_id=f"w-{idx}")

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(run_worker, range(4)))

    # At most 1 pending offer per order, and at most 1 pending offer per rider (capacity=1)
    for oid in order_ids:
        cnt = db_session.scalar(
            select(func.count()).select_from(RiderOffer).where(
                RiderOffer.order_id == oid, RiderOffer.status == OfferStatus.PENDING.value
            )
        )
        assert cnt <= 1

    for rid in rider_ids:
        cnt = db_session.scalar(
            select(func.count()).select_from(RiderOffer).where(
                RiderOffer.rider_id == rid, RiderOffer.status == OfferStatus.PENDING.value
            )
        )
        assert cnt <= 1
