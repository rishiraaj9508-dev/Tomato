import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.dependencies import AuthenticatedUser
from app.models.operations import (
    DispatchOutbox,
    OfferStatus,
    OutboxStatus,
    RestaurantProfile,
    RiderOffer,
    RiderProfile,
)
from app.models.order import Order, OrderStatus
from app.models.user import UserRole
from app.services import location_service, tracking_service

logger = logging.getLogger(__name__)

ACTIVE_ORDER_STATUSES = (OrderStatus.READY.value, OrderStatus.PICKED_UP.value)
OPEN_OUTBOX = (OutboxStatus.PENDING.value, OutboxStatus.PROCESSING.value)


def _now() -> datetime:
    return datetime.now(UTC)


def ensure_outbox(db: Session, order_id: int, *, delay_seconds: int = 0, error: str | None = None) -> None:
    open_row = db.scalar(
        select(DispatchOutbox).where(
            DispatchOutbox.order_id == order_id,
            DispatchOutbox.status.in_(OPEN_OUTBOX),
        )
    )
    if open_row is not None:
        return
    attempt = db.scalar(
        select(func.coalesce(func.max(DispatchOutbox.attempt), 0)).where(DispatchOutbox.order_id == order_id)
    )
    db.add(
        DispatchOutbox(
            order_id=order_id,
            attempt=int(attempt or 0) + 1,
            status=OutboxStatus.PENDING.value,
            available_at=_now() + timedelta(seconds=delay_seconds),
            last_error=error,
        )
    )


def cancel_dispatch(db: Session, order_id: int) -> None:
    now = _now()
    offers = db.scalars(
        select(RiderOffer).where(
            RiderOffer.order_id == order_id,
            RiderOffer.status == OfferStatus.PENDING.value,
        )
    ).all()
    for offer in offers:
        offer.status = OfferStatus.CANCELLED.value
        offer.resolved_at = now
    rows = db.scalars(
        select(DispatchOutbox).where(
            DispatchOutbox.order_id == order_id,
            DispatchOutbox.status.in_(OPEN_OUTBOX),
        )
    ).all()
    for row in rows:
        row.status = OutboxStatus.DONE.value
        row.last_error = "cancelled"
        row.locked_at = None
        row.locked_by = None


def _active_assignments(db: Session, rider_id: int) -> int:
    value = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.rider_id == rider_id, Order.status.in_(ACTIVE_ORDER_STATUSES))
    )
    return int(value or 0)


def _pending_offers(db: Session, rider_id: int, *, exclude: uuid.UUID | None = None) -> int:
    stmt = select(func.count()).select_from(RiderOffer).where(
        RiderOffer.rider_id == rider_id,
        RiderOffer.status == OfferStatus.PENDING.value,
    )
    if exclude is not None:
        stmt = stmt.where(RiderOffer.id != exclude)
    return int(db.scalar(stmt) or 0)


def _schedule_retry(row: DispatchOutbox, error: str, *, increment: bool) -> None:
    """Schedule the outbox row for another attempt.

    Rules
    -----
    - ``no_eligible_rider``: **never** stop retrying.  Use exponential backoff
      (5 s × 2^(attempt-1)) capped at ``DISPATCH_RETRY_MAX_SECONDS`` (≤15 s).
      The order keeps pinging until a rider goes online, it is cancelled, or
      it is assigned.
    - ``redis_unavailable``: retry without counting against the ceiling
      (transient infrastructure fault).
    - Everything else (``restaurant_location_missing``, ``worker_error``):
      apply the ``DISPATCH_MAX_ATTEMPTS`` ceiling.  After that the row is
      marked FAILED so we do not spin forever on a data problem.
    """
    settings = get_settings()
    row.last_error = error
    row.locked_at = None
    row.locked_by = None

    # Determine backoff delay.
    # For no_eligible_rider use capped exponential so the worker does not
    # hammer the DB / Redis; for other errors use the flat retry interval.
    if error == "no_eligible_rider":
        # 5, 10, 12, 12, 12 … (capped)
        exp_delay = settings.DISPATCH_RETRY_SECONDS * (2 ** max(0, row.attempt - 1))
        delay = min(exp_delay, settings.DISPATCH_RETRY_MAX_SECONDS)
        row.attempt += 1          # count attempts so the log is useful
        row.status = OutboxStatus.PENDING.value
        row.available_at = _now() + timedelta(seconds=delay)
        return

    if error == "redis_unavailable":
        # transient — do not burn the ceiling
        row.status = OutboxStatus.PENDING.value
        row.available_at = _now() + timedelta(seconds=settings.DISPATCH_RETRY_SECONDS)
        return

    # Hard errors — apply ceiling
    if increment and row.attempt >= settings.DISPATCH_MAX_ATTEMPTS:
        row.status = OutboxStatus.FAILED.value
        logger.info(
            "dispatch stopped order_id=%s attempt=%s reason=%s",
            row.order_id,
            row.attempt,
            error,
        )
        return
    if increment:
        row.attempt += 1
    row.status = OutboxStatus.PENDING.value
    row.available_at = _now() + timedelta(seconds=settings.DISPATCH_RETRY_SECONDS)


def _claim_ids(db: Session, worker_id: str) -> list[int]:
    settings = get_settings()
    now = _now()
    stale_before = now - timedelta(seconds=settings.DISPATCH_LOCK_SECONDS)
    db.execute(
        update(DispatchOutbox)
        .where(
            DispatchOutbox.status == OutboxStatus.PROCESSING.value,
            DispatchOutbox.locked_at.is_not(None),
            DispatchOutbox.locked_at < stale_before,
        )
        .values(status=OutboxStatus.PENDING.value, locked_at=None, locked_by=None)
    )
    rows = db.scalars(
        select(DispatchOutbox)
        .where(
            DispatchOutbox.status == OutboxStatus.PENDING.value,
            DispatchOutbox.available_at <= now,
        )
        .order_by(DispatchOutbox.id)
        .limit(20)
        .with_for_update(skip_locked=True)
    ).all()
    ids: list[int] = []
    for row in rows:
        row.status = OutboxStatus.PROCESSING.value
        row.locked_at = now
        row.locked_by = worker_id
        ids.append(row.id)
    db.commit()
    return ids


def _handle_claimed(db: Session, outbox_id: int) -> str:
    settings = get_settings()
    row = db.scalar(select(DispatchOutbox).where(DispatchOutbox.id == outbox_id).with_for_update())
    if row is None or row.status != OutboxStatus.PROCESSING.value:
        return "skip"

    order = db.scalar(select(Order).where(Order.id == row.order_id).with_for_update())
    if order is None or order.status != OrderStatus.READY.value or order.rider_id is not None:
        row.status = OutboxStatus.DONE.value
        row.last_error = "not_dispatchable"
        row.locked_at = None
        row.locked_by = None
        return "done"

    pending = db.scalar(
        select(RiderOffer).where(
            RiderOffer.order_id == order.id,
            RiderOffer.status == OfferStatus.PENDING.value,
        )
    )
    if pending is not None:
        row.status = OutboxStatus.DONE.value
        row.last_error = "offer_already_pending"
        row.locked_at = None
        row.locked_by = None
        return "done"

    restaurant = db.get(RestaurantProfile, order.restaurant_id)
    if restaurant is None:
        _schedule_retry(row, "restaurant_location_missing", increment=True)
        return "retry"

    try:
        candidates = location_service.nearby(
            restaurant.lat, restaurant.lng, settings.DISPATCH_RADIUS_KM
        )
    except AppError:
        _schedule_retry(row, "redis_unavailable", increment=False)
        logger.warning("dispatch delayed order_id=%s reason=redis_unavailable", order.id)
        return "retry"

    already = set(
        db.scalars(select(RiderOffer.rider_id).where(RiderOffer.order_id == order.id)).all()
    )
    chosen: tuple[int, float] | None = None
    for rider_id, distance_km in candidates:
        if rider_id in already or distance_km > settings.DISPATCH_RADIUS_KM:
            continue
        profile = db.scalar(
            select(RiderProfile).where(RiderProfile.user_id == rider_id).with_for_update()
        )
        if profile is None or not profile.is_available:
            continue
        if _active_assignments(db, rider_id) + _pending_offers(db, rider_id) >= profile.capacity:
            continue
        chosen = (rider_id, distance_km)
        break

    if chosen is None:
        _schedule_retry(row, "no_eligible_rider", increment=True)
        logger.info("dispatch no eligible rider order_id=%s attempt=%s", order.id, row.attempt)
        return "retry"

    rider_id, distance_km = chosen
    offer = RiderOffer(
        order_id=order.id,
        rider_id=rider_id,
        status=OfferStatus.PENDING.value,
        distance_km=distance_km,
        expires_at=_now() + timedelta(seconds=settings.OFFER_TTL_SECONDS),
    )
    db.add(offer)
    row.status = OutboxStatus.DONE.value
    row.last_error = None
    row.locked_at = None
    row.locked_by = None
    db.flush()
    logger.info(
        "dispatch offer created order_id=%s rider_id=%s offer_id=%s distance_km=%.3f",
        order.id,
        rider_id,
        offer.id,
        distance_km,
    )
    return "offered"


def process_available(db: Session, worker_id: str = "worker") -> int:
    ids = _claim_ids(db, worker_id)
    offered = 0
    for outbox_id in ids:
        try:
            result = _handle_claimed(db, outbox_id)
            db.commit()
            if result == "offered":
                offered += 1
        except Exception:
            db.rollback()
            logger.exception("dispatch worker error outbox_id=%s", outbox_id)
            row = db.get(DispatchOutbox, outbox_id)
            if row is not None and row.status == OutboxStatus.PROCESSING.value:
                _schedule_retry(row, "worker_error", increment=False)
                db.commit()
    return offered


def expire_offers(db: Session) -> int:
    now = _now()
    offers = db.scalars(
        select(RiderOffer)
        .where(
            RiderOffer.status == OfferStatus.PENDING.value,
            RiderOffer.expires_at <= now,
        )
        .limit(50)
        .with_for_update(skip_locked=True)
    ).all()
    expired = 0
    for offer in offers:
        offer.status = OfferStatus.EXPIRED.value
        offer.resolved_at = now
        order = db.scalar(select(Order).where(Order.id == offer.order_id).with_for_update())
        if (
            order is not None
            and order.status == OrderStatus.READY.value
            and order.rider_id is None
        ):
            ensure_outbox(db, order.id)
        expired += 1
        logger.info(
            "dispatch offer expired order_id=%s rider_id=%s offer_id=%s",
            offer.order_id,
            offer.rider_id,
            offer.id,
        )
    db.commit()
    return expired


def list_offers(db: Session, rider_id: int, actor: AuthenticatedUser) -> list[RiderOffer]:
    if actor.role not in {UserRole.RIDER.value, UserRole.ADMIN.value}:
        raise AppError(403, "FORBIDDEN", "Not allowed for your role")
    if actor.role != UserRole.ADMIN.value and actor.id != rider_id:
        raise AppError(403, "FORBIDDEN", "You can only view your own offers")
    now = _now()
    return list(
        db.scalars(
            select(RiderOffer)
            .where(
                RiderOffer.rider_id == rider_id,
                RiderOffer.status == OfferStatus.PENDING.value,
                RiderOffer.expires_at > now,
            )
            .order_by(RiderOffer.created_at)
        ).all()
    )


def accept_offer(db: Session, rider_id: int, offer_id: uuid.UUID, actor: AuthenticatedUser) -> RiderOffer:
    if actor.role != UserRole.RIDER.value or actor.id != rider_id:
        raise AppError(403, "FORBIDDEN", "Only the offered rider can accept")

    settings = get_settings()
    now = _now()
    offer = db.scalar(select(RiderOffer).where(RiderOffer.id == offer_id).with_for_update())
    if offer is None:
        raise AppError(404, "NOT_FOUND", "Offer not found")
    if offer.rider_id != rider_id:
        raise AppError(403, "FORBIDDEN", "Offer belongs to another rider")
    if offer.status != OfferStatus.PENDING.value:
        raise AppError(409, "OFFER_NOT_PENDING", "Offer can no longer be accepted")

    order = db.scalar(select(Order).where(Order.id == offer.order_id).with_for_update())
    if order is None:
        raise AppError(404, "NOT_FOUND", "Order not found")

    if offer.expires_at <= now:
        offer.status = OfferStatus.EXPIRED.value
        offer.resolved_at = now
        if order.status == OrderStatus.READY.value and order.rider_id is None:
            ensure_outbox(db, order.id)
        db.commit()
        raise AppError(409, "OFFER_EXPIRED", "Offer has expired")

    if order.rider_id is not None or order.status != OrderStatus.READY.value:
        offer.status = OfferStatus.CANCELLED.value
        offer.resolved_at = now
        db.commit()
        raise AppError(409, "ALREADY_ASSIGNED", "Order is no longer available")

    profile = db.scalar(
        select(RiderProfile).where(RiderProfile.user_id == rider_id).with_for_update()
    )
    if profile is None or not profile.is_available:
        db.rollback()
        raise AppError(409, "RIDER_UNAVAILABLE", "Rider is not available")

    try:
        online = location_service.is_online(rider_id)
        location = location_service.get_location(rider_id) if online else None
    except AppError:
        db.rollback()
        raise
    if not online or location is None:
        db.rollback()
        raise AppError(409, "RIDER_OFFLINE", "Rider location is stale")

    restaurant = db.get(RestaurantProfile, order.restaurant_id)
    if restaurant is not None:
        from app.utils.geo import haversine_km

        distance = haversine_km(location["lat"], location["lng"], restaurant.lat, restaurant.lng)
        if distance > settings.DISPATCH_RADIUS_KM:
            offer.status = OfferStatus.EXPIRED.value
            offer.resolved_at = now
            ensure_outbox(db, order.id)
            db.commit()
            raise AppError(409, "OUT_OF_RANGE", "Rider is outside the dispatch radius")

    if _active_assignments(db, rider_id) + _pending_offers(db, rider_id, exclude=offer.id) >= profile.capacity:
        db.rollback()
        raise AppError(409, "CAPACITY_EXCEEDED", "Rider is at capacity")

    offer.status = OfferStatus.ACCEPTED.value
    offer.resolved_at = now
    order.rider_id = rider_id
    order.updated_at = now
    db.commit()
    db.refresh(offer)
    db.refresh(order)
    try:
        tracking_service.publish_assignment(order, db)
    except Exception:
        logger.warning("assignment event publish failed order_id=%s", order.id)
    logger.info(
        "dispatch offer accepted order_id=%s rider_id=%s offer_id=%s",
        order.id,
        rider_id,
        offer.id,
    )
    return offer
