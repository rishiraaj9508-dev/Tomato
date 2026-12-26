from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user, get_db
from app.core.exceptions import AppError
from app.models.order import Order
from app.models.user import UserRole
from app.services import payment_service

router = APIRouter(prefix="/payments", tags=["payments"])


class DemoPayRequest(BaseModel):
    order_id: int = Field(gt=0)


@router.post("/webhook")
async def webhook(request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    raw = await request.body()
    status_code, body = payment_service.handle_webhook(
        db, raw, request.headers.get("x-signature")
    )
    return JSONResponse(body, status_code=status_code)


@router.post("/demo")
def demo_pay(
    body: DemoPayRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    if not (settings.ALLOW_DEMO_PAY or settings.EVAL_MODE):
        raise AppError(404, "NOT_FOUND", "Not found")
    if current_user.role not in {UserRole.CUSTOMER.value, UserRole.ADMIN.value}:
        raise AppError(403, "FORBIDDEN", "Not allowed for your role")
    order = db.scalar(select(Order).where(Order.id == body.order_id).with_for_update())
    if order is None:
        raise AppError(404, "NOT_FOUND", "Order not found")
    if current_user.role == UserRole.CUSTOMER.value and order.customer_id != current_user.id:
        raise AppError(403, "FORBIDDEN", "You do not have access to this order")
    payment_service.mark_order_paid(order)
    db.commit()
    db.refresh(order)
    return {"order_id": order.id, "payment_status": order.payment_status}
