import json
import uuid

from app.models.order import Order, OrderStatus, PaymentStatus
from app.services import location_service, tracking_service
from app.services.auth_service import register_user


def _make_actor(client, db_session, role: str) -> tuple[int, dict[str, str]]:
    email = f"{role}-{uuid.uuid4().hex}@example.com"
    user = register_user(db_session, email=email, password="Password123!", role=role)
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    ).json()["access_token"]
    return user.id, {"Authorization": f"Bearer {token}"}


def test_sse_authorization_and_completed_order_closure(client, db_session):
    _, cust1_headers = _make_actor(client, db_session, "customer")
    _, cust2_headers = _make_actor(client, db_session, "customer")
    rest_id, _ = _make_actor(client, db_session, "restaurant")

    res = client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"name": "Idli", "qty": 1, "unit_price": "50.00"}]},
        headers={**cust1_headers, "Idempotency-Key": uuid.uuid4().hex},
    )
    order_id = res.json()["id"]

    # Unauthorized customer & missing auth
    assert client.get(f"/api/orders/{order_id}/track").status_code == 401
    assert client.get(f"/api/orders/{order_id}/track", headers=cust2_headers).status_code == 403

    # Mark delivered -> stream emits status and closes cleanly
    order = db_session.get(Order, order_id)
    order.status = OrderStatus.DELIVERED.value
    db_session.commit()

    with client.stream("GET", f"/api/orders/{order_id}/track", headers=cust1_headers) as stream_res:
        assert stream_res.status_code == 200
        assert "text/event-stream" in stream_res.headers["content-type"]
        body = "".join(stream_res.iter_text())
        assert "event: status" in body
        assert '"status":"DELIVERED"' in body


def test_location_status_eta_events_and_reconnection(client, db_session):
    _, cust_headers = _make_actor(client, db_session, "customer")
    rest_id, rest_headers = _make_actor(client, db_session, "restaurant")
    rider_id, rider_headers = _make_actor(client, db_session, "rider")

    res = client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"name": "Dosa", "qty": 2, "unit_price": "80.00"}]},
        headers={**cust_headers, "Idempotency-Key": uuid.uuid4().hex},
    )
    order_id = res.json()["id"]

    order = db_session.get(Order, order_id)
    order.payment_status = PaymentStatus.PAID.value
    order.rider_id = rider_id
    db_session.commit()

    client.post(f"/api/orders/{order_id}/status", json={"status": "ACCEPTED"}, headers=rest_headers)
    client.post(f"/api/orders/{order_id}/status", json={"status": "READY"}, headers=rest_headers)

    # Rider sends location ping -> triggers location + ETA event
    loc_res = client.post(
        f"/api/riders/{rider_id}/location",
        json={"lat": 28.6200, "lng": 77.2150},
        headers=rider_headers,
    )
    assert loc_res.status_code == 200

    log = tracking_service.read_log(order_id)
    location_events = [e for e in log if e["event"] == "location"]
    status_events = [e for e in log if e["event"] == "status"]
    assert len(status_events) >= 2
    assert len(location_events) == 1
    assert location_events[0]["data"]["eta_seconds"] is not None
    assert location_events[0]["data"]["lat"] == 28.6200

    # Mark delivered and reconnect with Last-Event-ID = 1 -> only newer events replayed
    order = db_session.get(Order, order_id)
    order.status = OrderStatus.DELIVERED.value
    db_session.commit()

    with client.stream(
        "GET",
        f"/api/orders/{order_id}/track",
        headers={**cust_headers, "Last-Event-ID": "1"},
    ) as reconnect_res:
        assert reconnect_res.status_code == 200
        body = "".join(reconnect_res.iter_text())
        assert "id: 1\n" not in body
        assert "event: location" in body
