import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime

from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.integrations.redis_client import get_redis, key
from app.models.operations import RestaurantProfile
from app.models.order import Order, OrderStatus
from app.services import eta_service, location_service

logger = logging.getLogger(__name__)

TERMINAL = {OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value}


def _channel(order_id: int) -> str:
    return key("order", str(order_id), "events")


def _log_key(order_id: int) -> str:
    return key("order", str(order_id), "log")


def _seq_key(order_id: int) -> str:
    return key("order", str(order_id), "seq")


def publish(order_id: int, event: str, data: dict) -> dict | None:
    try:
        redis = get_redis()
        seq = int(redis.incr(_seq_key(order_id)))
        envelope = {"id": seq, "event": event, "data": data}
        raw = json.dumps(envelope, separators=(",", ":"), default=str)
        pipe = redis.pipeline()
        pipe.rpush(_log_key(order_id), raw)
        pipe.ltrim(_log_key(order_id), -200, -1)
        pipe.expire(_log_key(order_id), 86400)
        pipe.expire(_seq_key(order_id), 86400)
        pipe.publish(_channel(order_id), raw)
        pipe.execute()
        return envelope
    except RedisError as exc:
        logger.warning(
            "tracking publish failed order_id=%s event=%s error=%s",
            order_id,
            event,
            exc.__class__.__name__,
        )
        return None


def read_log(order_id: int) -> list[dict]:
    try:
        raws = get_redis().lrange(_log_key(order_id), 0, -1)
    except RedisError as exc:
        raise AppError(503, "REDIS_UNAVAILABLE", "Tracking stream is unavailable") from exc
    return [json.loads(raw) for raw in raws]


def format_sse(event: str, data: dict, event_id: int | None = None) -> str:
    payload = json.dumps(data, separators=(",", ":"), default=str)
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    lines.append(f"data: {payload}")
    return "\n".join(lines) + "\n\n"


def _rider_point(order: Order) -> tuple[float, float] | None:
    if order.rider_id is None:
        return None
    try:
        location = location_service.get_location(order.rider_id)
    except AppError:
        return None
    if not location or not location.get("online"):
        return None
    return float(location["lat"]), float(location["lng"])


def snapshot(db: Session, order: Order) -> dict:
    restaurant = db.get(RestaurantProfile, order.restaurant_id)
    point = _rider_point(order)
    eta = eta_service.estimate_eta_seconds(order, point, restaurant)
    return {
        "order_id": order.id,
        "status": order.status,
        "rider_id": order.rider_id,
        "payment_status": order.payment_status,
        "eta_seconds": eta,
        "timestamp": datetime.now(UTC).isoformat(),
    }


def publish_status(order: Order, db: Session | None = None) -> None:
    if db is None:
        publish(
            order.id,
            "status",
            {
                "order_id": order.id,
                "status": order.status,
                "rider_id": order.rider_id,
                "payment_status": order.payment_status,
                "eta_seconds": None,
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )
        return
    publish(order.id, "status", snapshot(db, order))


def publish_assignment(order: Order, db: Session) -> None:
    body = snapshot(db, order)
    publish(order.id, "assignment", body)
    publish(order.id, "status", body)


def fanout_rider_location(db: Session, rider_id: int, lat: float, lng: float, timestamp: str) -> None:
    orders = db.scalars(
        select(Order).where(
            Order.rider_id == rider_id,
            Order.status.in_([OrderStatus.READY.value, OrderStatus.PICKED_UP.value]),
        )
    ).all()
    for order in orders:
        restaurant = db.get(RestaurantProfile, order.restaurant_id)
        eta = eta_service.estimate_eta_seconds(order, (lat, lng), restaurant)
        publish(
            order.id,
            "location",
            {
                "order_id": order.id,
                "rider_id": rider_id,
                "lat": lat,
                "lng": lng,
                "eta_seconds": eta,
                "timestamp": timestamp,
            },
        )


def iter_order_events(
    maker: sessionmaker[Session],
    order_id: int,
    last_event_id: int | None,
) -> Iterator[str]:
    try:
        history = read_log(order_id)
    except AppError:
        history = []

    sent_status = False
    for envelope in history:
        if last_event_id is not None and int(envelope["id"]) <= last_event_id:
            continue
        yield format_sse(envelope["event"], envelope["data"], int(envelope["id"]))
        if envelope["event"] == "status":
            sent_status = True
            if envelope["data"].get("status") in TERMINAL:
                return

    with maker() as db:
        order = db.get(Order, order_id)
        if order is None:
            return
        current = snapshot(db, order)
        status = order.status
    if not sent_status:
        yield format_sse("status", current, None)
        if status in TERMINAL:
            return

    try:
        pubsub = get_redis().pubsub(ignore_subscribe_messages=True)
        pubsub.subscribe(_channel(order_id))
    except RedisError as exc:
        logger.warning("tracking subscribe failed order_id=%s error=%s", order_id, exc.__class__.__name__)
        yield format_sse(
            "error",
            {"order_id": order_id, "message": "Live updates are unavailable"},
            None,
        )
        return

    heartbeat_every = max(1, get_settings().HEARTBEAT_SECONDS)
    quiet = 0
    try:
        while True:
            try:
                message = pubsub.get_message(timeout=1.0)
            except RedisError:
                logger.warning("tracking read failed order_id=%s", order_id)
                break
            if message and message.get("type") == "message":
                quiet = 0
                envelope = json.loads(message["data"])
                if last_event_id is not None and int(envelope["id"]) <= last_event_id:
                    continue
                yield format_sse(envelope["event"], envelope["data"], int(envelope["id"]))
                if envelope["data"].get("status") in TERMINAL or (
                    envelope["event"] == "status" and envelope["data"].get("status") in TERMINAL
                ):
                    return
                continue
            quiet += 1
            if quiet >= heartbeat_every:
                quiet = 0
                with maker() as db:
                    order = db.get(Order, order_id)
                    current_status = order.status if order is not None else None
                yield format_sse(
                    "heartbeat",
                    {"order_id": order_id, "timestamp": datetime.now(UTC).isoformat()},
                    None,
                )
                if current_status in TERMINAL:
                    with maker() as db:
                        order = db.get(Order, order_id)
                        if order is not None:
                            yield format_sse("status", snapshot(db, order), None)
                    return
    finally:
        try:
            pubsub.close()
        except RedisError:
            logger.warning("tracking pubsub close failed order_id=%s", order_id)
