import hashlib
import hmac
import json
import logging
import time
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.operations import PaymentEvent
from app.models.order import Order, PaymentStatus

logger = logging.getLogger(__name__)

SUPPORTED_EVENT = "payment.succeeded"


def _error(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def _parse_signature(header: str) -> tuple[int, str]:
    parts: dict[str, str] = {}
    for item in header.split(","):
        if "=" not in item:
            continue
        key, value = item.split("=", 1)
        parts[key.strip()] = value.strip()
    if "t" not in parts or "v1" not in parts:
        raise AppError(401, "INVALID_SIGNATURE", "Invalid signature header")
    try:
        timestamp = int(parts["t"])
    except ValueError as exc:
        raise AppError(401, "INVALID_SIGNATURE", "Invalid signature timestamp") from exc
    return timestamp, parts["v1"]


def verify_signature(raw_body: bytes, header: str | None) -> None:
    settings = get_settings()
    if not header:
        raise AppError(401, "INVALID_SIGNATURE", "Missing webhook signature")
    if not settings.PAYMENT_WEBHOOK_SECRET:
        raise AppError(503, "WEBHOOK_NOT_CONFIGURED", "Payment webhook is not configured")

    timestamp, provided = _parse_signature(header)
    now = int(time.time())
    if abs(now - timestamp) > settings.PAYMENT_WEBHOOK_TOLERANCE_SECONDS:
        raise AppError(401, "SIGNATURE_EXPIRED", "Webhook timestamp is outside the allowed window")

    signed = f"{timestamp}.".encode() + raw_body
    expected = hmac.new(
        settings.PAYMENT_WEBHOOK_SECRET.encode(),
        signed,
        hashlib.sha256,
    ).hexdigest()
    if len(provided) != len(expected) or not hmac.compare_digest(expected, provided):
        raise AppError(401, "INVALID_SIGNATURE", "Invalid webhook signature")


def _load_completed(db: Session, event_id: str) -> PaymentEvent | None:
    deadline = time.time() + 2
    while time.time() < deadline:
        db.rollback()
        row = db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id))
        if row is not None and row.outcome != "processing":
            return row
        time.sleep(0.02)
    return db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id))


def _store(
    db: Session,
    *,
    event_id: str,
    event_type: str,
    order_id: int | None,
    amount: Decimal | None,
    outcome: str,
    status_code: int,
    body: dict,
) -> PaymentEvent:
    existing = db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id))
    if existing is not None and existing.outcome != "processing":
        return existing
    if existing is None:
        existing = PaymentEvent(
            event_id=event_id,
            event_type=event_type,
            order_id=order_id,
            amount=amount,
            outcome="processing",
            response_status=status_code,
            response_body=body,
        )
        db.add(existing)
        try:
            db.flush()
        except IntegrityError:
            completed = _load_completed(db, event_id)
            if completed is None:
                raise AppError(503, "WEBHOOK_BUSY", "Duplicate webhook is still processing")
            return completed
    existing.event_type = event_type
    existing.order_id = order_id
    existing.amount = amount
    existing.outcome = outcome
    existing.response_status = status_code
    existing.response_body = body
    db.commit()
    db.refresh(existing)
    logger.info("payment webhook stored event_id=%s outcome=%s", event_id, outcome)
    return existing


def mark_order_paid(order: Order) -> None:
    order.payment_status = PaymentStatus.PAID.value
    from datetime import UTC, datetime

    order.updated_at = datetime.now(UTC)


def handle_webhook(db: Session, raw_body: bytes, signature_header: str | None) -> tuple[int, dict]:
    verify_signature(raw_body, signature_header)
    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise AppError(422, "VALIDATION_ERROR", "Webhook body must be JSON") from exc
    if not isinstance(payload, dict) or "id" not in payload or "type" not in payload:
        raise AppError(422, "VALIDATION_ERROR", "Webhook payload requires id and type")

    event_id = str(payload["id"])
    event_type = str(payload["type"])
    existing = db.scalar(select(PaymentEvent).where(PaymentEvent.event_id == event_id))
    if existing is not None and existing.outcome != "processing":
        return existing.response_status, existing.response_body

    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    if event_type != SUPPORTED_EVENT:
        saved = _store(
            db,
            event_id=event_id,
            event_type=event_type,
            order_id=None,
            amount=None,
            outcome="unsupported",
            status_code=400,
            body=_error("UNSUPPORTED_EVENT", "Unsupported event type"),
        )
        return saved.response_status, saved.response_body

    try:
        order_id = int(data["order_id"])
        amount = Decimal(str(data["amount"])).quantize(Decimal("0.01"))
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise AppError(422, "VALIDATION_ERROR", "Webhook data requires order_id and amount") from exc

    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        saved = _store(
            db,
            event_id=event_id,
            event_type=event_type,
            order_id=order_id,
            amount=amount,
            outcome="unknown_order",
            status_code=404,
            body=_error("NOT_FOUND", "Order not found"),
        )
        return saved.response_status, saved.response_body

    expected = Decimal(order.total).quantize(Decimal("0.01"))
    if amount != expected:
        saved = _store(
            db,
            event_id=event_id,
            event_type=event_type,
            order_id=order_id,
            amount=amount,
            outcome="amount_mismatch",
            status_code=409,
            body=_error("AMOUNT_MISMATCH", "Payment amount does not match the order total"),
        )
        return saved.response_status, saved.response_body

    mark_order_paid(order)
    saved = _store(
        db,
        event_id=event_id,
        event_type=event_type,
        order_id=order_id,
        amount=amount,
        outcome="applied",
        status_code=200,
        body={
            "received": True,
            "event_id": event_id,
            "order_id": order.id,
            "payment_status": order.payment_status,
        },
    )
    return saved.response_status, saved.response_body
