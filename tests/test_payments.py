from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
import time
import uuid

from sqlalchemy import func, select

from app.core.config import get_settings
from app.models.operations import PaymentEvent
from app.models.order import Order, PaymentStatus
from app.services.auth_service import register_user


def _sign(raw_body: bytes, secret: str, timestamp: int | None = None) -> str:
    ts = int(time.time()) if timestamp is None else timestamp
    signed = f"{ts}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def _setup_order(client, db_session) -> int:
    c_email = f"cust-{uuid.uuid4().hex}@example.com"
    r_email = f"rest-{uuid.uuid4().hex}@example.com"
    register_user(db_session, c_email, "Password123!", "customer")
    rest = register_user(db_session, r_email, "Password123!", "restaurant")
    token = client.post("/api/auth/login", json={"email": c_email, "password": "Password123!"}).json()["access_token"]
    res = client.post(
        "/api/orders",
        json={"restaurant_id": rest.id, "items": [{"name": "Thali", "qty": 1, "unit_price": "100.00"}]},
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": uuid.uuid4().hex},
    )
    assert res.status_code == 201
    return res.json()["id"]


def test_valid_webhook_updates_payment_status_and_handles_duplicate(client, db_session):
    order_id = _setup_order(client, db_session)
    secret = get_settings().PAYMENT_WEBHOOK_SECRET
    payload = {"id": f"evt_{uuid.uuid4().hex}", "type": "payment.succeeded", "data": {"order_id": order_id, "amount": 100}}
    raw = json.dumps(payload).encode("utf-8")
    sig = _sign(raw, secret)

    r1 = client.post("/api/payments/webhook", content=raw, headers={"X-Signature": sig, "Content-Type": "application/json"})
    assert r1.status_code == 200

    db_session.expire_all()
    order = db_session.get(Order, order_id)
    assert order.payment_status == PaymentStatus.PAID.value

    # Duplicate replay is idempotent
    r2 = client.post("/api/payments/webhook", content=raw, headers={"X-Signature": sig, "Content-Type": "application/json"})
    assert r2.status_code == 200


def test_forged_signature_modified_body_and_expired_timestamp(client, db_session):
    order_id = _setup_order(client, db_session)
    secret = get_settings().PAYMENT_WEBHOOK_SECRET
    payload = {"id": f"evt_{uuid.uuid4().hex}", "type": "payment.succeeded", "data": {"order_id": order_id, "amount": 100}}
    raw = json.dumps(payload).encode("utf-8")

    # Invalid signature
    bad_sig = _sign(raw, "wrong_secret")
    assert client.post("/api/payments/webhook", content=raw, headers={"X-Signature": bad_sig}).status_code == 401

    # Modified body
    good_sig = _sign(raw, secret)
    tampered = json.dumps({**payload, "data": {"order_id": order_id, "amount": 1}}).encode("utf-8")
    assert client.post("/api/payments/webhook", content=tampered, headers={"X-Signature": good_sig}).status_code == 401

    # Expired timestamp
    old_sig = _sign(raw, secret, timestamp=int(time.time()) - 3600)
    assert client.post("/api/payments/webhook", content=raw, headers={"X-Signature": old_sig}).status_code == 401


def test_amount_mismatch_unknown_order_and_unsupported_event(client, db_session):
    order_id = _setup_order(client, db_session)
    secret = get_settings().PAYMENT_WEBHOOK_SECRET

    # Amount mismatch
    p_amt = json.dumps({"id": f"evt_{uuid.uuid4().hex}", "type": "payment.succeeded", "data": {"order_id": order_id, "amount": 50}}).encode()
    assert client.post("/api/payments/webhook", content=p_amt, headers={"X-Signature": _sign(p_amt, secret)}).status_code == 409

    # Unknown order
    p_unk = json.dumps({"id": f"evt_{uuid.uuid4().hex}", "type": "payment.succeeded", "data": {"order_id": 999999, "amount": 100}}).encode()
    assert client.post("/api/payments/webhook", content=p_unk, headers={"X-Signature": _sign(p_unk, secret)}).status_code == 404

    # Unsupported event type
    p_unsup = json.dumps({"id": f"evt_{uuid.uuid4().hex}", "type": "payment.unknown", "data": {"order_id": order_id, "amount": 100}}).encode()
    res_unsup = client.post("/api/payments/webhook", content=p_unsup, headers={"X-Signature": _sign(p_unsup, secret)})
    assert res_unsup.status_code == 400


def test_concurrent_duplicate_webhook_delivery(client, db_session):
    order_id = _setup_order(client, db_session)
    secret = get_settings().PAYMENT_WEBHOOK_SECRET
    evt_id = f"evt_{uuid.uuid4().hex}"
    raw = json.dumps({"id": evt_id, "type": "payment.succeeded", "data": {"order_id": order_id, "amount": 100}}).encode()
    sig = _sign(raw, secret)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda _: client.post("/api/payments/webhook", content=raw, headers={"X-Signature": sig}),
                range(6),
            )
        )

    assert all(r.status_code == 200 for r in results)
    cnt = db_session.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.event_id == evt_id))
    assert cnt == 1
