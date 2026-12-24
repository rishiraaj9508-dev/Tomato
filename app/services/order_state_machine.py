from app.core.exceptions import AppError
from app.models.order import OrderStatus, PaymentStatus
from app.models.user import UserRole

ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PLACED: {OrderStatus.ACCEPTED, OrderStatus.CANCELLED},
    OrderStatus.ACCEPTED: {OrderStatus.READY, OrderStatus.CANCELLED},
    OrderStatus.READY: {OrderStatus.PICKED_UP, OrderStatus.CANCELLED},
    OrderStatus.PICKED_UP: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}

TARGET_STATUS_ROLES: dict[OrderStatus, set[str]] = {
    OrderStatus.ACCEPTED: {UserRole.RESTAURANT.value},
    OrderStatus.READY: {UserRole.RESTAURANT.value},
    OrderStatus.PICKED_UP: {UserRole.RIDER.value},
    OrderStatus.DELIVERED: {UserRole.RIDER.value},
    OrderStatus.CANCELLED: {
        UserRole.CUSTOMER.value,
        UserRole.RESTAURANT.value,
        UserRole.ADMIN.value,
    },
}

STATUS_TIMESTAMP_FIELD: dict[OrderStatus, str] = {
    OrderStatus.ACCEPTED: "accepted_at",
    OrderStatus.READY: "ready_at",
    OrderStatus.PICKED_UP: "picked_up_at",
    OrderStatus.DELIVERED: "delivered_at",
    OrderStatus.CANCELLED: "cancelled_at",
}


def validate_role_for_transition(actor_role: str, target_status: OrderStatus) -> None:
    allowed_roles = TARGET_STATUS_ROLES.get(target_status, set())
    if actor_role not in allowed_roles:
        raise AppError(403, "FORBIDDEN", "Not allowed for your role")


def validate_transition(
    current_status: OrderStatus,
    target_status: OrderStatus,
    actor_role: str,
    payment_status: PaymentStatus,
) -> None:
    if target_status not in ALLOWED_TRANSITIONS.get(current_status, set()):
        raise AppError(
            409,
            "ILLEGAL_TRANSITION",
            f"Cannot transition order from {current_status.value} to {target_status.value}",
        )

    if target_status == OrderStatus.ACCEPTED and payment_status != PaymentStatus.PAID:
        raise AppError(
            409,
            "PAYMENT_REQUIRED",
            "Order cannot be accepted before payment succeeds",
        )

    if (
        target_status == OrderStatus.CANCELLED
        and current_status == OrderStatus.READY
        and actor_role != UserRole.ADMIN.value
    ):
        raise AppError(
            409,
            "ILLEGAL_TRANSITION",
            "Only admin can cancel an order once it is READY",
        )
