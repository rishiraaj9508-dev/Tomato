import hashlib
import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser
from app.core.exceptions import AppError
from app.models.operations import RestaurantProfile
from app.models.order import (
    IdempotencyRecord,
    Order,
    OrderEvent,
    OrderStatus,
    PaymentStatus,
)
from app.models.user import User, UserRole
from app.services import dispatch_service, tracking_service
from app.schemas.order import OrderCreateRequest
from app.services.order_state_machine import (
    STATUS_TIMESTAMP_FIELD,
    validate_role_for_transition,
    validate_transition,
)

logger = logging.getLogger(__name__)


def _compute_request_hash(payload: OrderCreateRequest) -> str:
    canonical = payload.model_dump(mode="json")
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _calculate_total(payload: OrderCreateRequest) -> Decimal:
    total = sum(
        (item.unit_price * item.qty for item in payload.items),
        start=Decimal("0.00"),
    )
    return total.quantize(Decimal("0.01"))


def _assert_order_access(order: Order, actor: AuthenticatedUser) -> None:
    if actor.role == UserRole.ADMIN.value:
        return
    if actor.role == UserRole.CUSTOMER.value and order.customer_id == actor.id:
        return
    if actor.role == UserRole.RESTAURANT.value and order.restaurant_id == actor.id:
        return
    if actor.role == UserRole.RIDER.value and order.rider_id == actor.id:
        return
    raise AppError(403, "FORBIDDEN", "You do not have access to this order")


def create_order(
    db: Session,
    customer_id: int,
    payload: OrderCreateRequest,
    idempotency_key: str,
) -> tuple[Order, bool]:
    request_hash = _compute_request_hash(payload)

    restaurant = db.scalar(
        select(User).where(User.id == payload.restaurant_id, User.role == UserRole.RESTAURANT.value)
    )
    if restaurant is None:
        raise AppError(404, "NOT_FOUND", "Restaurant not found")

    items_json = [item.model_dump(mode="json") for item in payload.items]
    total = _calculate_total(payload)
    delivery_lat = payload.delivery_lat
    delivery_lng = payload.delivery_lng
    if (delivery_lat is None) != (delivery_lng is None):
        raise AppError(422, "VALIDATION_ERROR", "delivery_lat and delivery_lng must both be set")
    if delivery_lat is None or delivery_lng is None:
        profile = db.get(RestaurantProfile, payload.restaurant_id)
        if profile is not None:
            delivery_lat = profile.lat + 0.01
            delivery_lng = profile.lng + 0.01
        else:
            settings = get_settings()
            delivery_lat = settings.CITY_LAT
            delivery_lng = settings.CITY_LNG

    order = Order(
        customer_id=customer_id,
        restaurant_id=payload.restaurant_id,
        items=items_json,
        total=total,
        delivery_lat=delivery_lat,
        delivery_lng=delivery_lng,
        status=OrderStatus.PLACED.value,
        payment_status=PaymentStatus.PENDING.value,
    )

    try:
        db.add(order)
        db.flush()

        record = IdempotencyRecord(
            customer_id=customer_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            order_id=order.id,
        )
        db.add(record)
        db.add(
            OrderEvent(
                order_id=order.id,
                from_status=None,
                to_status=OrderStatus.PLACED.value,
                actor_id=customer_id,
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_record = db.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.customer_id == customer_id,
                IdempotencyRecord.idempotency_key == idempotency_key,
            )
        )
        if existing_record is None:
            raise
        if existing_record.request_hash != request_hash:
            logger.warning(
                "Idempotency conflict customer_id=%s key=%s", customer_id, idempotency_key
            )
            raise AppError(409, "KEY_REUSED", "Idempotency key used for a different payload")
        existing_order = db.get(Order, existing_record.order_id)
        assert existing_order is not None
        logger.info("Idempotent replay order_id=%s customer_id=%s", existing_order.id, customer_id)
        return existing_order, False

    db.refresh(order)
    logger.info("Created order_id=%s customer_id=%s total=%s", order.id, customer_id, order.total)
    return order, True


def list_orders(db: Session, actor: AuthenticatedUser) -> list[Order]:
    stmt = select(Order).order_by(Order.id.desc()).limit(100)
    if actor.role == UserRole.CUSTOMER.value:
        stmt = stmt.where(Order.customer_id == actor.id)
    elif actor.role == UserRole.RESTAURANT.value:
        stmt = stmt.where(Order.restaurant_id == actor.id)
    elif actor.role == UserRole.RIDER.value:
        stmt = stmt.where(Order.rider_id == actor.id)
    return list(db.scalars(stmt).all())


def get_order(db: Session, order_id: int, actor: AuthenticatedUser) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise AppError(404, "NOT_FOUND", "Order not found")
    _assert_order_access(order, actor)
    return order


def transition_order_status(
    db: Session,
    order_id: int,
    target_status: OrderStatus,
    actor: AuthenticatedUser,
) -> Order:
    validate_role_for_transition(actor.role, target_status)

    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        db.rollback()
        raise AppError(404, "NOT_FOUND", "Order not found")

    try:
        _assert_order_access(order, actor)
        current_status = OrderStatus(order.status)
        payment_status = PaymentStatus(order.payment_status)
        validate_transition(
            current_status=current_status,
            target_status=target_status,
            actor_role=actor.role,
            payment_status=payment_status,
        )
    except AppError:
        db.rollback()
        raise

    now = datetime.now(UTC)
    order.status = target_status.value
    order.updated_at = now
    ts_field = STATUS_TIMESTAMP_FIELD.get(target_status)
    if ts_field is not None:
        setattr(order, ts_field, now)

    db.add(
        OrderEvent(
            order_id=order.id,
            from_status=current_status.value,
            to_status=target_status.value,
            actor_id=actor.id,
        )
    )
    if target_status == OrderStatus.READY:
        dispatch_service.ensure_outbox(db, order.id)
    if target_status == OrderStatus.CANCELLED:
        dispatch_service.cancel_dispatch(db, order.id)
    db.commit()
    db.refresh(order)
    try:
        tracking_service.publish_status(order, db)
    except Exception:
        logger.warning("status event publish failed order_id=%s", order.id)
    logger.info(
        "Order transition order_id=%s %s -> %s by actor_id=%s (%s)",
        order.id,
        current_status.value,
        target_status.value,
        actor.id,
        actor.role,
    )
    return order
