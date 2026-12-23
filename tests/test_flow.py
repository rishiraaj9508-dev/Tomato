import uuid
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from app.auth import create_user
from app.main import app

def test_flow():
    with TestClient(app) as c:
        def account(role):
            email = f"{uuid.uuid4().hex}@example.com"
            uid = create_user(email, "password123", role)
            token = c.post("/auth/login", json={"email": email, "password": "password123"}).json()["token"]
            return uid, {"Authorization": f"Bearer {token}"}

        (_, cust), (rest_id, rest) = account("customer"), account("restaurant")
        (rider_id, rider), (_, other), (_, admin) = account("rider"), account("rider"), account("admin")
        body = {"restaurant_id": rest_id, "items": [{"name": "Dosa", "qty": 2}]}
        headers = {**cust, "Idempotency-Key": uuid.uuid4().hex}

        with ThreadPoolExecutor(10) as ex:
            res = list(ex.map(lambda _: c.post("/orders", json=body, headers=headers), range(10)))
        assert sorted(r.status_code for r in res) == [200] * 9 + [201]
        assert len({r.json()["id"] for r in res}) == 1
        oid = res[0].json()["id"]

        move = lambda s, h: c.post(f"/orders/{oid}/status/{s}", headers=h).status_code
        assert move("DELIVERED", rider) == 409
        assert move("ACCEPTED", rest) == 409          # unpaid
        assert c.post(f"/orders/{oid}/dev/{rider_id}", headers=admin).status_code == 200
        assert move("ACCEPTED", rest) == 200
        assert move("READY", rest) == 200
        assert move("PICKED_UP", other) == 409        # not the assigned rider
        assert move("PICKED_UP", cust) == 403
        assert move("CANCELLED", cust) == 409         # too late
        assert move("PICKED_UP", rider) == 200
        assert move("DELIVERED", rider) == 200

        assert c.post("/orders", json=body).status_code == 401
        bad = c.post("/auth/register", json={"email": "x@example.com", "password": "password123", "role": "admin"})
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "VALIDATION_ERROR"
