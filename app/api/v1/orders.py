from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from app.core.dependencies import AuthenticatedUser, get_current_user, get_db, require_role
from app.models.user import UserRole
from app.schemas.order import OrderCreateRequest, OrderResponse, OrderStatusUpdateRequest
from app.services import order_service

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderResponse, status_code=201)
def create_order(
    body: OrderCreateRequest,
    response: Response,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=128),
    current_user: AuthenticatedUser = Depends(require_role(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> OrderResponse:
    order, created = order_service.create_order(
        db=db,
        customer_id=current_user.id,
        payload=body,
        idempotency_key=idempotency_key,
    )
    if not created:
        response.status_code = 200
    return OrderResponse.model_validate(order)


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: int,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    order = order_service.get_order(db=db, order_id=order_id, actor=current_user)
    return OrderResponse.model_validate(order)


@router.post("/{order_id}/status", response_model=OrderResponse)
def update_order_status(
    order_id: int,
    body: OrderStatusUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    order = order_service.transition_order_status(
        db=db,
        order_id=order_id,
        target_status=body.status,
        actor=current_user,
    )
    return OrderResponse.model_validate(order)
