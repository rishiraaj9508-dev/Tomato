from datetime import UTC, datetime, timedelta
from unittest.mock import patch
import uuid

from app.integrations.llm_client import LLMError
from app.models.order import Order, OrderEvent
from app.services.auth_service import register_user


def _make_actor(client, db_session, role: str) -> tuple[int, dict[str, str]]:
    email = f"{role}-{uuid.uuid4().hex}@example.com"
    user = register_user(db_session, email=email, password="Password123!", role=role)
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    ).json()["access_token"]
    return user.id, {"Authorization": f"Bearer {token}"}


def test_grounded_support_and_ownership_and_no_fabricated_eta(client, db_session):
    _, cust1_headers = _make_actor(client, db_session, "customer")
    _, cust2_headers = _make_actor(client, db_session, "customer")
    rest_id, _ = _make_actor(client, db_session, "restaurant")

    order_id = client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"name": "Pasta", "qty": 1, "unit_price": "220.00"}]},
        headers={**cust1_headers, "Idempotency-Key": uuid.uuid4().hex},
    ).json()["id"]

    # Ownership check
    assert client.post("/api/support/ask", json={"order_id": order_id, "question": "Where is my order?"}, headers=cust2_headers).status_code == 403

    # Grounded response with no fabricated ETA when rider location is unavailable
    res = client.post(
        "/api/support/ask",
        json={"order_id": order_id, "question": "Where is my order?"},
        headers=cust1_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["order_id"] == order_id
    assert body["status"] == "PLACED"
    assert body["eta_seconds"] is None
    assert body["grounded"] is True


def test_delay_classification_and_llm_provider_failure_fallback(client, db_session):
    _, cust_headers = _make_actor(client, db_session, "customer")
    rest_id, _ = _make_actor(client, db_session, "restaurant")

    order_id = client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"name": "Burger", "qty": 1, "unit_price": "180.00"}]},
        headers={**cust_headers, "Idempotency-Key": uuid.uuid4().hex},
    ).json()["id"]

    # Backdate order creation to trigger PAYMENT_DELAY
    order = db_session.get(Order, order_id)
    order.created_at = datetime.now(UTC) - timedelta(minutes=10)
    db_session.commit()

    with patch("app.services.support_service.run_tool_loop", side_effect=LLMError("Provider timeout")):
        res = client.post(
            "/api/support/ask",
            json={"order_id": order_id, "question": "Why is my order late?"},
            headers=cust_headers,
        )

    assert res.status_code == 200
    body = res.json()
    assert body["grounded"] is True
    assert body["status"] == "PLACED"
    assert body["delay_reason"] == "PAYMENT_DELAY"
    assert isinstance(body["evidence"], list) and len(body["evidence"]) > 0
    assert isinstance(body["confidence"], float) and 0.0 <= body["confidence"] <= 1.0
