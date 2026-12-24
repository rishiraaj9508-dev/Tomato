import uuid

from app.models.order import Order, PaymentStatus
from app.services.auth_service import register_user


def _make_user_and_headers(client, db_session, role: str) -> tuple[int, dict[str, str]]:
    email = f"{role}-{uuid.uuid4().hex}@example.com"
    user = register_user(db_session, email=email, password="Password123!", role=role)
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    ).json()["access_token"]
    return user.id, {"Authorization": f"Bearer {token}"}


def _create_order(client, cust_headers, rest_id) -> int:
    res = client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"name": "Pizza", "qty": 1, "unit_price": "300.00"}]},
        headers={**cust_headers, "Idempotency-Key": uuid.uuid4().hex},
    )
    assert res.status_code == 201
    return res.json()["id"]


def test_every_valid_state_transition_and_timestamps(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, rest_headers = _make_user_and_headers(client, db_session, "restaurant")
    rider_id, rider_headers = _make_user_and_headers(client, db_session, "rider")

    order_id = _create_order(client, cust_headers, rest_id)

    # Mark paid and assign rider in DB (payment webhook & dispatch are later milestones)
    order = db_session.get(Order, order_id)
    order.payment_status = PaymentStatus.PAID.value
    order.rider_id = rider_id
    db_session.commit()

    r1 = client.post(f"/api/orders/{order_id}/status", json={"status": "ACCEPTED"}, headers=rest_headers)
    assert r1.status_code == 200
    assert r1.json()["status"] == "ACCEPTED"
    assert r1.json()["accepted_at"] is not None

    r2 = client.post(f"/api/orders/{order_id}/status", json={"status": "READY"}, headers=rest_headers)
    assert r2.status_code == 200
    assert r2.json()["status"] == "READY"
    assert r2.json()["ready_at"] is not None

    r3 = client.post(f"/api/orders/{order_id}/status", json={"status": "PICKED_UP"}, headers=rider_headers)
    assert r3.status_code == 200
    assert r3.json()["status"] == "PICKED_UP"
    assert r3.json()["picked_up_at"] is not None

    r4 = client.post(f"/api/orders/{order_id}/status", json={"status": "DELIVERED"}, headers=rider_headers)
    assert r4.status_code == 200
    assert r4.json()["status"] == "DELIVERED"
    assert r4.json()["delivered_at"] is not None


def test_acceptance_before_successful_payment_returns_409(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, rest_headers = _make_user_and_headers(client, db_session, "restaurant")

    order_id = _create_order(client, cust_headers, rest_id)

    res = client.post(f"/api/orders/{order_id}/status", json={"status": "ACCEPTED"}, headers=rest_headers)
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "PAYMENT_REQUIRED"


def test_illegal_state_transitions_return_409(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, rest_headers = _make_user_and_headers(client, db_session, "restaurant")
    rider_id, rider_headers = _make_user_and_headers(client, db_session, "rider")

    order_id = _create_order(client, cust_headers, rest_id)
    order = db_session.get(Order, order_id)
    order.payment_status = PaymentStatus.PAID.value
    order.rider_id = rider_id
    db_session.commit()

    # Skip ACCEPTED -> READY directly
    assert client.post(f"/api/orders/{order_id}/status", json={"status": "READY"}, headers=rest_headers).status_code == 409
    # Skip to DELIVERED
    assert client.post(f"/api/orders/{order_id}/status", json={"status": "DELIVERED"}, headers=rider_headers).status_code == 409

    # Move to ACCEPTED then READY -> customer cannot cancel READY
    assert client.post(f"/api/orders/{order_id}/status", json={"status": "ACCEPTED"}, headers=rest_headers).status_code == 200
    assert client.post(f"/api/orders/{order_id}/status", json={"status": "READY"}, headers=rest_headers).status_code == 200
    assert client.post(f"/api/orders/{order_id}/status", json={"status": "CANCELLED"}, headers=cust_headers).status_code == 409


def test_cancellation_rules_and_terminal_state(client, db_session):
    _, cust_headers = _make_user_and_headers(client, db_session, "customer")
    rest_id, rest_headers = _make_user_and_headers(client, db_session, "restaurant")
    _, admin_headers = _make_user_and_headers(client, db_session, "admin")

    # Customer cancels PLACED order
    order_1 = _create_order(client, cust_headers, rest_id)
    c1 = client.post(f"/api/orders/{order_1}/status", json={"status": "CANCELLED"}, headers=cust_headers)
    assert c1.status_code == 200
    assert c1.json()["status"] == "CANCELLED"
    assert c1.json()["cancelled_at"] is not None

    # Cannot transition out of CANCELLED
    assert client.post(f"/api/orders/{order_1}/status", json={"status": "ACCEPTED"}, headers=rest_headers).status_code == 409

    # Admin can cancel READY order
    order_2 = _create_order(client, cust_headers, rest_id)
    row2 = db_session.get(Order, order_2)
    row2.payment_status = PaymentStatus.PAID.value
    db_session.commit()
    assert client.post(f"/api/orders/{order_2}/status", json={"status": "ACCEPTED"}, headers=rest_headers).status_code == 200
    assert client.post(f"/api/orders/{order_2}/status", json={"status": "READY"}, headers=rest_headers).status_code == 200
    c2 = client.post(f"/api/orders/{order_2}/status", json={"status": "CANCELLED"}, headers=admin_headers)
    assert c2.status_code == 200
    assert c2.json()["status"] == "CANCELLED"
