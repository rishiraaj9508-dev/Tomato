from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import uuid
from sqlalchemy import func, select

from app.models.order import Order, OrderEvent, PaymentStatus
from app.services.auth_service import register_user


def _make_user_and_headers(client, db_session, role: str) -> tuple[int, dict[str, str]]:
    email = f"{role}-{uuid.uuid4().hex}@example.com"
    user = register_user(db_session, email=email, password="Password123!", role=role)
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    ).json()["access_token"]
    return user.id, {"Authorization": f"Bearer {token}"}


def test_successful_order_creation(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, _ = _make_user_and_headers(client, db_session, "restaurant")

    payload = {
        "restaurant_id": rest_id,
        "items": [
            {"name": "Masala Dosa", "qty": 2, "unit_price": "120.50"},
            {"name": "Filter Coffee", "qty": 1, "unit_price": "45.00"},
        ],
    }
    res = client.post(
        "/api/orders",
        json=payload,
        headers={**cust_headers, "Idempotency-Key": uuid.uuid4().hex},
    )
    assert res.status_code == 201
    data = res.json()
    assert isinstance(data["id"], int)
    assert data["status"] == "PLACED"
    assert data["payment_status"] == "PENDING"
    assert Decimal(str(data["total"])) == Decimal("286.00")


def test_duplicate_idempotency_key_returns_existing_order(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, _ = _make_user_and_headers(client, db_session, "restaurant")

    key = uuid.uuid4().hex
    payload = {
        "restaurant_id": rest_id,
        "items": [{"name": "Idli", "qty": 3, "unit_price": "30.00"}],
    }

    first = client.post("/api/orders", json=payload, headers={**cust_headers, "Idempotency-Key": key})
    second = client.post("/api/orders", json=payload, headers={**cust_headers, "Idempotency-Key": key})

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]

    count = db_session.scalar(select(func.count(Order.id)))
    assert count == 1


def test_concurrent_duplicate_idempotency_key_creates_single_order(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, _ = _make_user_and_headers(client, db_session, "restaurant")

    key = uuid.uuid4().hex
    payload = {
        "restaurant_id": rest_id,
        "items": [{"name": "Biryani", "qty": 1, "unit_price": "250.00"}],
    }
    headers = {**cust_headers, "Idempotency-Key": key}

    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: client.post("/api/orders", json=payload, headers=headers), range(8)))

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [200] * 7 + [201]
    assert len({r.json()["id"] for r in responses}) == 1


def test_same_idempotency_key_different_payload_returns_409(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, _ = _make_user_and_headers(client, db_session, "restaurant")

    key = uuid.uuid4().hex
    payload_a = {
        "restaurant_id": rest_id,
        "items": [{"name": "Paneer Tikka", "qty": 1, "unit_price": "200.00"}],
    }
    payload_b = {
        "restaurant_id": rest_id,
        "items": [{"name": "Paneer Tikka", "qty": 2, "unit_price": "200.00"}],
    }

    first = client.post("/api/orders", json=payload_a, headers={**cust_headers, "Idempotency-Key": key})
    assert first.status_code == 201

    conflict = client.post("/api/orders", json=payload_b, headers={**cust_headers, "Idempotency-Key": key})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "KEY_REUSED"


def test_unauthorized_order_access(client, db_session):
    _, cust1_headers = _make_user_and_headers(client, db_session, "customer")
    _, cust2_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, rest_headers = _make_user_and_headers(client, db_session, "restaurant")
    _, other_rest_headers = _make_user_and_headers(client, db_session, "restaurant")
    rider_id, rider_headers = _make_user_and_headers(client, db_session, "rider")
    _, other_rider_headers = _make_user_and_headers(client, db_session, "rider")
    _, admin_headers = _make_user_and_headers(client, db_session, "admin")

    res = client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"name": "Thali", "qty": 1, "unit_price": "180.00"}]},
        headers={**cust1_headers, "Idempotency-Key": uuid.uuid4().hex},
    )
    order_id = res.json()["id"]

    # Assign rider in DB for verification
    order = db_session.get(Order, order_id)
    order.rider_id = rider_id
    db_session.commit()

    # Unauthenticated
    assert client.get(f"/api/orders/{order_id}").status_code == 401

    # Authorized actors
    assert client.get(f"/api/orders/{order_id}", headers=cust1_headers).status_code == 200
    assert client.get(f"/api/orders/{order_id}", headers=rest_headers).status_code == 200
    assert client.get(f"/api/orders/{order_id}", headers=rider_headers).status_code == 200
    assert client.get(f"/api/orders/{order_id}", headers=admin_headers).status_code == 200

    # Unauthorized actors
    assert client.get(f"/api/orders/{order_id}", headers=cust2_headers).status_code == 403
    assert client.get(f"/api/orders/{order_id}", headers=other_rest_headers).status_code == 403
    assert client.get(f"/api/orders/{order_id}", headers=other_rider_headers).status_code == 403


def test_concurrent_attempts_to_update_same_order(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, rest_headers = _make_user_and_headers(client, db_session, "restaurant")

    res = client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"name": "Roll", "qty": 2, "unit_price": "90.00"}]},
        headers={**cust_headers, "Idempotency-Key": uuid.uuid4().hex},
    )
    order_id = res.json()["id"]

    order = db_session.get(Order, order_id)
    order.payment_status = PaymentStatus.PAID.value
    db_session.commit()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda _: client.post(
                    f"/api/orders/{order_id}/status",
                    json={"status": "ACCEPTED"},
                    headers=rest_headers,
                ),
                range(6),
            )
        )

    codes = sorted(r.status_code for r in results)
    assert codes == [200] + [409] * 5

    events = db_session.scalars(
        select(OrderEvent).where(OrderEvent.order_id == order_id, OrderEvent.to_status == "ACCEPTED")
    ).all()
    assert len(events) == 1
