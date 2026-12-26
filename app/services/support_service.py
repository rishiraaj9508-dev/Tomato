import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser
from app.core.exceptions import AppError
from app.integrations.llm_client import LLMError, run_tool_loop
from app.models.operations import RestaurantProfile
from app.models.order import Order, OrderEvent, OrderStatus, PaymentStatus
from app.models.user import UserRole
from app.services import eta_service, location_service
from app.services.order_service import get_order

logger = logging.getLogger(__name__)

STATUS_TEXT = {
    OrderStatus.PLACED.value: "Your order has been placed and is waiting for the restaurant.",
    OrderStatus.ACCEPTED.value: "The restaurant has accepted your order and is preparing it.",
    OrderStatus.READY.value: "Your order is ready and is waiting for a rider.",
    OrderStatus.PICKED_UP.value: "Your order has been picked up and is on the way.",
    OrderStatus.DELIVERED.value: "Your order has been delivered.",
    OrderStatus.CANCELLED.value: "Your order has been cancelled.",
}

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "Read the authenticated customer's order status from the database.",
            "parameters": {"type": "object", "properties": {"order_id": {"type": "integer"}}, "required": ["order_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_rider_location",
            "description": "Read the assigned rider's live location. Returns unavailable when there is no fresh ping.",
            "parameters": {"type": "object", "properties": {"order_id": {"type": "integer"}}, "required": ["order_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_eta",
            "description": "Calculate a straight-line ETA from live location. Do not invent an ETA.",
            "parameters": {"type": "object", "properties": {"order_id": {"type": "integer"}}, "required": ["order_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_events",
            "description": "Read the order's status history.",
            "parameters": {"type": "object", "properties": {"order_id": {"type": "integer"}}, "required": ["order_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "classify_delay_reason",
            "description": "Classify a delay from timestamps. Use UNKNOWN when evidence is weak.",
            "parameters": {"type": "object", "properties": {"order_id": {"type": "integer"}}, "required": ["order_id"]},
        },
    },
]


def _own_order(db: Session, order_id: int, user_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise AppError(404, "NOT_FOUND", "Order not found")
    if order.customer_id != user_id:
        raise AppError(403, "FORBIDDEN", "You do not have access to this order")
    return order


def get_order_status(db: Session, order_id: int, user_id: int) -> dict:
    order = _own_order(db, order_id, user_id)
    return {
        "order_id": order.id,
        "status": order.status,
        "payment_status": order.payment_status,
        "rider_id": order.rider_id,
    }


def get_rider_location(db: Session, order_id: int, user_id: int) -> dict:
    order = _own_order(db, order_id, user_id)
    if order.rider_id is None:
        return {"available": False, "reason": "No rider is assigned"}
    try:
        location = location_service.get_location(order.rider_id)
    except AppError:
        return {"available": False, "reason": "Live location is unavailable"}
    if not location or not location.get("online"):
        return {"available": False, "reason": "No fresh rider location"}
    return {
        "available": True,
        "rider_id": order.rider_id,
        "lat": location["lat"],
        "lng": location["lng"],
        "timestamp": location["timestamp"],
    }


def get_order_eta(db: Session, order_id: int, user_id: int) -> dict:
    order = _own_order(db, order_id, user_id)
    location = get_rider_location(db, order_id, user_id)
    if not location.get("available"):
        return {
            "eta_seconds": None,
            "available": False,
            "reason": location.get("reason", "No live location"),
            "method": "haversine",
        }
    restaurant = db.get(RestaurantProfile, order.restaurant_id)
    eta = eta_service.estimate_eta_seconds(
        order, (float(location["lat"]), float(location["lng"])), restaurant
    )
    if eta is None:
        return {
            "eta_seconds": None,
            "available": False,
            "reason": "Destination or rider location is missing",
            "method": "haversine",
        }
    return {
        "eta_seconds": eta,
        "available": True,
        "method": "haversine",
        "limitation": "Straight-line estimate at the configured average speed, not a road route.",
    }


def get_order_events(db: Session, order_id: int, user_id: int) -> dict:
    order = _own_order(db, order_id, user_id)
    events = db.scalars(
        select(OrderEvent).where(OrderEvent.order_id == order.id).order_by(OrderEvent.id)
    ).all()
    return {
        "order_id": order.id,
        "events": [
            {
                "from_status": event.from_status,
                "to_status": event.to_status,
                "created_at": event.created_at.isoformat(),
            }
            for event in events
        ],
    }


def classify_delay_reason(db: Session, order_id: int, user_id: int) -> dict:
    order = _own_order(db, order_id, user_id)
    settings = get_settings()
    now = datetime.now(UTC)
    evidence: list[str] = []

    def age(start: datetime | None) -> float | None:
        if start is None:
            return None
        if start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        return (now - start).total_seconds()

    if order.payment_status != PaymentStatus.PAID.value and order.status == OrderStatus.PLACED.value:
        waited = age(order.created_at) or 0
        evidence.append(f"Payment status is {order.payment_status} and the order is still PLACED.")
        if waited >= settings.PAYMENT_DELAY_SECONDS:
            evidence.append(f"It has been waiting {int(waited)} seconds.")
            return _delay("PAYMENT_DELAY", evidence, 0.86)
        evidence.append("The wait is still inside the normal payment window.")
        return _delay("UNKNOWN", evidence, 0.35)

    if order.status in {OrderStatus.PLACED.value, OrderStatus.ACCEPTED.value}:
        start = order.accepted_at or order.created_at
        waited = age(start) or 0
        evidence.append(f"Order status is {order.status}.")
        if waited >= settings.PREP_DELAY_SECONDS:
            evidence.append(f"Preparation has been underway for {int(waited)} seconds.")
            return _delay("RESTAURANT_PREPARATION_DELAY", evidence, 0.8)
        evidence.append("Preparation time is still inside the normal window.")
        return _delay("UNKNOWN", evidence, 0.4)

    if order.status == OrderStatus.READY.value and order.rider_id is None:
        waited = age(order.ready_at) or 0
        evidence.append("The order is READY and has no assigned rider.")
        if waited >= settings.ASSIGN_DELAY_SECONDS:
            evidence.append(f"It has been waiting for a rider for {int(waited)} seconds.")
            return _delay("RIDER_ASSIGNMENT_DELAY", evidence, 0.84)
        evidence.append("Rider assignment is still inside the normal window.")
        return _delay("UNKNOWN", evidence, 0.4)

    if order.status == OrderStatus.PICKED_UP.value:
        waited = age(order.picked_up_at) or 0
        evidence.append("The order has been picked up.")
        if waited >= settings.TRAVEL_DELAY_SECONDS:
            evidence.append(f"The rider has been traveling for {int(waited)} seconds.")
            return _delay("RIDER_TRAVEL_DELAY", evidence, 0.72)
        evidence.append("Travel time is still inside the normal window.")
        return _delay("UNKNOWN", evidence, 0.35)

    evidence.append(f"Order status is {order.status}. No delay threshold has been exceeded.")
    return _delay("UNKNOWN", evidence, 0.3)


def _delay(reason: str, evidence: list[str], confidence: float) -> dict:
    return {"delay_reason": reason, "evidence": evidence, "confidence": confidence}


def _render(status: str, eta: int | None, delay: dict | None, question: str) -> str:
    parts = [STATUS_TEXT.get(status, "The order status is unavailable.")]
    if eta is None and status in {OrderStatus.READY.value, OrderStatus.PICKED_UP.value, OrderStatus.ACCEPTED.value}:
        parts.append("A live rider location is not available, so there is no ETA.")
    elif eta is not None and status not in {OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value}:
        minutes = max(1, round(eta / 60)) if eta else 0
        parts.append(
            f"The straight-line estimate is about {minutes} minutes ({eta} seconds). This is not a road travel time."
        )
    if delay is not None and any(word in question.lower() for word in ("late", "delay", "why")):
        if delay["delay_reason"] == "UNKNOWN" or delay["confidence"] < 0.6:
            parts.append("There is not enough evidence to classify a delay.")
        else:
            parts.append(
                f"Based on the order timeline, the delay category is {delay['delay_reason']} "
                f"(confidence {delay['confidence']})."
            )
            parts.append("Evidence: " + " ".join(delay["evidence"]))
    return " ".join(parts)


def _consistent(answer: str, status: str, eta: int | None) -> bool:
    upper = answer.upper()
    for known in STATUS_TEXT:
        if known != status and known in upper:
            return False
    if eta is None and "minutes" in answer.lower() and any(char.isdigit() for char in answer):
        return False
    return True


def ask(db: Session, actor: AuthenticatedUser, order_id: int, question: str) -> dict:
    if actor.role != UserRole.CUSTOMER.value:
        raise AppError(403, "FORBIDDEN", "Only customers can use support")
    order = get_order(db, order_id, actor)
    calls = {"n": 0}

    def executor(name: str, arguments: dict) -> dict:
        calls["n"] += 1
        if calls["n"] > 6:
            return {"error": "tool_limit"}
        supplied = arguments.get("order_id")
        if supplied is not None and supplied != order.id:
            logger.info("support tool ignored mismatched order_id actor_id=%s", actor.id)
        if name == "get_order_status":
            return get_order_status(db, order.id, actor.id)
        if name == "get_rider_location":
            return get_rider_location(db, order.id, actor.id)
        if name == "get_order_eta":
            return get_order_eta(db, order.id, actor.id)
        if name == "get_order_events":
            return get_order_events(db, order.id, actor.id)
        if name == "classify_delay_reason":
            return classify_delay_reason(db, order.id, actor.id)
        return {"error": "unknown_tool"}

    status_info = executor("get_order_status", {"order_id": order.id})
    eta_info = executor("get_order_eta", {"order_id": order.id})
    delay = None
    if any(word in question.lower() for word in ("late", "delay", "why")):
        delay = executor("classify_delay_reason", {"order_id": order.id})

    llm_text = None
    try:
        llm_text = run_tool_loop(
            system=(
                "You are Tomato Live support. Answer only from tool results. "
                "Never invent an order status or an ETA. The customer id is already authenticated."
            ),
            user=question,
            tools=TOOL_DEFINITIONS,
            executor=executor,
        )
    except LLMError:
        logger.warning("support LLM failed order_id=%s; using backend facts", order.id)
        llm_text = None

    eta = eta_info.get("eta_seconds") if isinstance(eta_info, dict) else None
    template = _render(status_info["status"], eta, delay, question)
    answer = llm_text.strip() if isinstance(llm_text, str) and llm_text.strip() else template
    if not _consistent(answer, status_info["status"], eta):
        answer = template

    result = {
        "answer": answer,
        "order_id": order.id,
        "status": status_info["status"],
        "eta_seconds": eta,
        "grounded": True,
    }
    if delay is not None:
        result["delay_reason"] = delay["delay_reason"]
        result["evidence"] = delay["evidence"]
        result["confidence"] = delay["confidence"]
    return result
