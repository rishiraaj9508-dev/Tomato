from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field

from app.models.order import OrderStatus


class OrderItemSchema(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    qty: int = Field(ge=1, le=50)
    unit_price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


class OrderCreateRequest(BaseModel):
    restaurant_id: int = Field(gt=0)
    items: list[OrderItemSchema] = Field(min_length=1, max_length=30)
    delivery_lat: float | None = Field(default=None, ge=-90, le=90)
    delivery_lng: float | None = Field(default=None, ge=-180, le=180)


class OrderStatusUpdateRequest(BaseModel):
    status: OrderStatus


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    restaurant_id: int
    rider_id: int | None
    items: list[dict]
    total: Decimal
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    status: str
    payment_status: str
    created_at: datetime
    updated_at: datetime
    accepted_at: datetime | None
    ready_at: datetime | None
    picked_up_at: datetime | None
    delivered_at: datetime | None
    cancelled_at: datetime | None
