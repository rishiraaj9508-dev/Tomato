"""
POST /api/eval/actors — fast bulk actor provisioning.

Performance approach:
- Hash the shared eval password once up front (Argon2 is the bottleneck).
- Insert all users of each role in one flush, then all profiles in one flush,
  then commit once per role group. This reduces round-trips from O(n) to O(1).
- Location updates go to Redis in parallel after the DB commit.
"""
import uuid
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.dependencies import get_db
from app.core.exceptions import AppError
from app.core.security import create_access_token, hash_password
from app.models.operations import RestaurantProfile, RiderProfile
from app.models.user import User, UserRole
from app.services import location_service

router = APIRouter(prefix="/eval", tags=["evaluation"])

EVAL_PASSWORD = "EvalPass123!"


class Point(BaseModel):
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)


class EvalActorsRequest(BaseModel):
    riders:        int = Field(default=5,  ge=0, le=500)
    restaurants:   int = Field(default=2,  ge=0, le=100)
    customers:     int = Field(default=5,  ge=0, le=500)
    near:          Point | None = None
    rider_capacity: int = Field(default=2, ge=1, le=20)


@router.post("/actors")
def create_eval_actors(body: EvalActorsRequest, db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    if not settings.EVAL_MODE:
        raise AppError(404, "NOT_FOUND", "Not found")

    base_lat = body.near.lat if body.near else settings.CITY_LAT
    base_lng = body.near.lng if body.near else settings.CITY_LNG

    # Hash once — Argon2 is expensive; sharing the hash across eval users is
    # safe because they are throwaway accounts.
    pw_hash = hash_password(EVAL_PASSWORD)

    # ── Riders ───────────────────────────────────────────────────────────────
    riders_out: list[dict] = []
    if body.riders > 0:
        rider_users = [
            User(email=f"eval-rider-{uuid.uuid4().hex}@example.com",
                 password_hash=pw_hash, role=UserRole.RIDER.value)
            for _ in range(body.riders)
        ]
        db.add_all(rider_users)
        db.flush()  # populate .id

        profiles = [
            RiderProfile(user_id=u.id, capacity=body.rider_capacity, is_available=True)
            for u in rider_users
        ]
        db.add_all(profiles)
        db.commit()

        # Push locations to Redis (outside DB transaction; failures are non-fatal)
        for idx, u in enumerate(rider_users):
            lat = base_lat + (idx % 10) * 0.001
            lng = base_lng + (idx // 10) * 0.001
            try:
                location_service.update_rider_location(u.id, lat, lng)
            except Exception:
                pass
            riders_out.append({
                "id": str(u.id),
                "token": create_access_token(u.id, u.role),
                "capacity": body.rider_capacity,
            })

    # ── Restaurants ──────────────────────────────────────────────────────────
    restaurants_out: list[dict] = []
    if body.restaurants > 0:
        rest_users = [
            User(email=f"eval-rest-{uuid.uuid4().hex}@example.com",
                 password_hash=pw_hash, role=UserRole.RESTAURANT.value)
            for _ in range(body.restaurants)
        ]
        db.add_all(rest_users)
        db.flush()

        rest_profiles = [
            RestaurantProfile(
                user_id=u.id,
                name=f"Eval Restaurant {i+1}",
                lat=base_lat + (i % 5) * 0.0005,
                lng=base_lng + (i // 5) * 0.0005,
            )
            for i, u in enumerate(rest_users)
        ]
        db.add_all(rest_profiles)
        db.commit()

        for u in rest_users:
            restaurants_out.append({
                "id": str(u.id),
                "token": create_access_token(u.id, u.role),
            })

    # ── Customers ────────────────────────────────────────────────────────────
    customers_out: list[dict] = []
    if body.customers > 0:
        cust_users = [
            User(email=f"eval-cust-{uuid.uuid4().hex}@example.com",
                 password_hash=pw_hash, role=UserRole.CUSTOMER.value)
            for _ in range(body.customers)
        ]
        db.add_all(cust_users)
        db.commit()

        for u in cust_users:
            customers_out.append({
                "id": str(u.id),
                "token": create_access_token(u.id, u.role),
            })

    return {
        "riders":      riders_out,
        "restaurants": restaurants_out,
        "customers":   customers_out,
    }
