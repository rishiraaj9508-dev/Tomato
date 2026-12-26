from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import uuid

from sqlalchemy import select

from app.models.operations import (
    DispatchOutbox,
    OfferStatus,
    OutboxStatus,
    RestaurantProfile,
    RiderOffer,
    RiderProfile,
)
from app.models.order import Order, OrderStatus, PaymentStatus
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
        json={"restaurant_id": rest_id, "items": [{"name": "Thali", "qty": 1, "unit_price": "150.00"}]},
        headers={**cust_headers, "Idempotency-Key": uuid.uuid4().hex},
    )
    assert res.status_code == 201
    order_id = res.json()["id"]
    order = db_session.get(Order, order_id)
    order.payment_status = PaymentStatus.PAID.value
    db_session.commit()

    assert client.post(f"/api/orders/{order_id}/status", json={"status": "ACCEPTED"}, headers=rest_headers).status_code == 200
    assert client.post(f"/api/orders/{order_id}/status", json={"status": "READY"}, headers=rest_headers).status_code == 200
    return order_id


def test_nearest_rider_selection_and_acceptance(client, db_session):
    _, cust_headers = _make_actor(client, db_session, "customer")
    rest_id, rest_headers = _make_actor(client, db_session, "restaurant")
    near_rider_id, near_headers = _make_actor(client, db_session, "rider")
    far_rider_id, _ = _make_actor(client, db_session, "rider")

    rest_profile = db_session.get(RestaurantProfile, rest_id)
    rest_profile.lat, rest_profile.lng = 28.6139, 77.2090
    db_session.commit()

    # Near rider (~0.1km away) vs far rider (~2km away)
    location_service.update_rider_location(near_rider_id, 28.6145, 77.2095)
    location_service.update_rider_location(far_rider_id, 28.6300, 77.2250)

    order_id = _create_ready_order(client, db_session, cust_headers, rest_id, rest_headers)

    offered = dispatch_service.process_available(db_session, worker_id="test-worker")
    assert offered == 1

    offers_res = client.get(f"/api/riders/{near_rider_id}/offers", headers=near_headers)
    assert offers_res.status_code == 200
    offers = offers_res.json()["offers"]
    assert len(offers) == 1
    assert offers[0]["order_id"] == str(order_id)

    offer_id = offers[0]["offer_id"]
    accept_res = client.post(f"/api/riders/{near_rider_id}/offers/{offer_id}/accept", headers=near_headers)
    assert accept_res.status_code == 200
    assert accept_res.json()["status"] == "ACCEPTED"

    db_session.expire_all()
    order = db_session.get(Order, order_id)
    assert order.rider_id == near_rider_id


def test_capacity_constraint_skips_full_rider(client, db_session):
    _, cust_headers = _make_actor(client, db_session, "customer")
    rest_id, rest_headers = _make_actor(client, db_session, "restaurant")
    rider1_id, rider1_headers = _make_actor(client, db_session, "rider")
    rider2_id, rider2_headers = _make_actor(client, db_session, "rider")

    r1_profile = db_session.get(RiderProfile, rider1_id)
    r1_profile.capacity = 1
    db_session.commit()

    location_service.update_rider_location(rider1_id, 28.6140, 77.2091)
    location_service.update_rider_location(rider2_id, 28.6180, 77.2130)

    order1 = _create_ready_order(client, db_session, cust_headers, rest_id, rest_headers)
    order2 = _create_ready_order(client, db_session, cust_headers, rest_id, rest_headers)

    dispatch_service.process_available(db_session, worker_id="test-worker")

    r1_offers = client.get(f"/api/riders/{rider1_id}/offers", headers=rider1_headers).json()["offers"]
    r2_offers = client.get(f"/api/riders/{rider2_id}/offers", headers=rider2_headers).json()["offers"]
    assert len(r1_offers) == 1
    assert len(r2_offers) == 1
    assert {r1_offers[0]["order_id"], r2_offers[0]["order_id"]} == {str(order1), str(order2)}


def test_offer_expiry_and_sequential_fallback(client, db_session):
    _, cust_headers = _make_actor(client, db_session, "customer")
    rest_id, rest_headers = _make_actor(client, db_session, "restaurant")
    rider1_id, rider1_headers = _make_actor(client, db_session, "rider")
    rider2_id, rider2_headers = _make_actor(client, db_session, "rider")

    location_service.update_rider_location(rider1_id, 28.6140, 77.2091)
    location_service.update_rider_location(rider2_id, 28.6180, 77.2130)

    order_id = _create_ready_order(client, db_session, cust_headers, rest_id, rest_headers)
    dispatch_service.process_available(db_session, worker_id="test-worker")

    offer1 = db_session.scalar(select(RiderOffer).where(RiderOffer.order_id == order_id))
    assert offer1.rider_id == rider1_id

    # Force expiry
    offer1.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    db_session.commit()

    # Accepting expired offer fails with 409
    exp_res = client.post(f"/api/riders/{rider1_id}/offers/{offer1.id}/accept", headers=rider1_headers)
    assert exp_res.status_code == 409

    # Worker runs again -> falls back to rider2
    dispatch_service.process_available(db_session, worker_id="test-worker")
    r2_offers = client.get(f"/api/riders/{rider2_id}/offers", headers=rider2_headers).json()["offers"]
    assert len(r2_offers) == 1
    assert r2_offers[0]["order_id"] == str(order_id)


def test_worker_crash_recovery_reclaims_stale_processing_outbox(client, db_session):
    _, cust_headers = _make_actor(client, db_session, "customer")
    rest_id, rest_headers = _make_actor(client, db_session, "restaurant")
    rider_id, _ = _make_actor(client, db_session, "rider")

    location_service.update_rider_location(rider_id, 28.6140, 77.2091)
    order_id = _create_ready_order(client, db_session, cust_headers, rest_id, rest_headers)

    outbox = db_session.scalar(select(DispatchOutbox).where(DispatchOutbox.order_id == order_id))
    outbox.status = OutboxStatus.PROCESSING.value
    outbox.locked_by = "crashed-worker"
    outbox.locked_at = datetime.now(UTC) - timedelta(minutes=5)
    db_session.commit()

    offered = dispatch_service.process_available(db_session, worker_id="recovery-worker")
    assert offered == 1
    offer = db_session.scalar(select(RiderOffer).where(RiderOffer.order_id == order_id))
    assert offer is not None and offer.rider_id == rider_id
