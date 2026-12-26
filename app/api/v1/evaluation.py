import uuid
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.dependencies import get_db
from app.core.exceptions import AppError
from app.core.security import create_access_token
from app.models.operations import RestaurantProfile, RiderProfile
from app.models.user import UserRole
from app.services import auth_service, location_service

router = APIRouter(prefix="/eval", tags=["evaluation"])


class Point(BaseModel):
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)


class EvalActorsRequest(BaseModel):
    riders: int = Field(default=5, ge=0, le=500)
    restaurants: int = Field(default=2, ge=0, le=100)
    customers: int = Field(default=5, ge=0, le=500)
    near: Point | None = None
    rider_capacity: int = Field(default=2, ge=1, le=20)


@router.post("/actors")
def create_eval_actors(body: EvalActorsRequest, db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    if not settings.EVAL_MODE:
        raise AppError(404, "NOT_FOUND", "Not found")

    base_lat = body.near.lat if body.near else settings.CITY_LAT
    base_lng = body.near.lng if body.near else settings.CITY_LNG

    riders_out: list[dict] = []
    restaurants_out: list[dict] = []
    customers_out: list[dict] = []

    for idx in range(body.riders):
        email = f"eval-rider-{uuid.uuid4().hex}@example.com"
        user = auth_service.register_user(db, email, "EvalPass123!", UserRole.RIDER.value)
        profile = db.get(RiderProfile, user.id)
        if profile is not None:
            profile.capacity = body.rider_capacity
            profile.is_available = True
            db.commit()
        lat = base_lat + (idx % 10) * 0.001
        lng = base_lng + (idx // 10) * 0.001
        location_service.update_rider_location(user.id, lat, lng)
        token = create_access_token(user.id, user.role)
        riders_out.append({"id": str(user.id), "token": token, "capacity": body.rider_capacity})

    for idx in range(body.restaurants):
        email = f"eval-rest-{uuid.uuid4().hex}@example.com"
        user = auth_service.register_user(db, email, "EvalPass123!", UserRole.RESTAURANT.value)
        rest_profile = db.get(RestaurantProfile, user.id)
        if rest_profile is not None:
            rest_profile.lat = base_lat + (idx % 5) * 0.0005
            rest_profile.lng = base_lng + (idx // 5) * 0.0005
            db.commit()
        token = create_access_token(user.id, user.role)
        restaurants_out.append({"id": str(user.id), "token": token})

    for _ in range(body.customers):
        email = f"eval-cust-{uuid.uuid4().hex}@example.com"
        user = auth_service.register_user(db, email, "EvalPass123!", UserRole.CUSTOMER.value)
        token = create_access_token(user.id, user.role)
        customers_out.append({"id": str(user.id), "token": token})

    return {
        "riders": riders_out,
        "restaurants": restaurants_out,
        "customers": customers_out,
    }
