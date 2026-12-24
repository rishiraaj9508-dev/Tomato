import uuid
from concurrent.futures import ThreadPoolExecutor

from app.models.order import Order, PaymentStatus
from app.services.auth_service import register_user


def test_end_to_end_order_flow(client, db_session):
    def account(role: str):
        email = f"{role}-{uuid.uuid4().hex}@example.com"
        user = register_user(db_session, email=email, password="password123", role=role)
        token = client.post(
            "/api/auth/login",
            json={"email": email, "password": "password123"},
        ).json()["access_token"]
        return user.id, {"Authorization": f"Bearer {token}"}

    _, cust = account("customer")
    rest_id, rest = account("restaurant")
    rider_id, rider = account("rider")
    _, other_rider = account("rider")

    body = {"restaurant_id": rest_id, "items": [{"name": "Dosa", "qty": 2, "unit_price": "75.00"}]}
    headers = {**cust, "Idempotency-Key": uuid.uuid4().hex}

    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda _: client.post("/api/orders", json=body, headers=headers), range(6)))
    assert sorted(r.status_code for r in res) == [200] * 5 + [201]
    assert len({r.json()["id"] for r in res}) == 1
    oid = res[0].json()["id"]

    move = lambda s, h: client.post(f"/api/orders/{oid}/status", json={"status": s}, headers=h).status_code

    assert move("DELIVERED", rider) == 403  # rider not assigned yet
    assert move("ACCEPTED", rest) == 409   # unpaid

    order = db_session.get(Order, oid)
    order.payment_status = PaymentStatus.PAID.value
    order.rider_id = rider_id
    db_session.commit()

    assert move("ACCEPTED", rest) == 200
    assert move("READY", rest) == 200
    assert move("PICKED_UP", other_rider) == 403
    assert move("PICKED_UP", cust) == 403
    assert move("CANCELLED", cust) == 409
    assert move("PICKED_UP", rider) == 200
    assert move("DELIVERED", rider) == 200
