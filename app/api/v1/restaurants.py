from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.dependencies import AuthenticatedUser, get_current_user, get_db
from app.services import restaurant_service

router = APIRouter(prefix="/restaurants", tags=["restaurants"])


class RestaurantUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


@router.get("")
def list_restaurants(
    _: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = restaurant_service.list_restaurants(db)
    return {
        "restaurants": [
            {"id": row.user_id, "name": row.name, "lat": row.lat, "lng": row.lng}
            for row in rows
        ]
    }


@router.put("/me")
def update_me(
    body: RestaurantUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    profile = restaurant_service.update_restaurant(
        db, current_user, name=body.name, lat=body.lat, lng=body.lng
    )
    return {"id": profile.user_id, "name": profile.name, "lat": profile.lat, "lng": profile.lng}
