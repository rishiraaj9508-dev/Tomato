from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import AuthenticatedUser
from app.core.exceptions import AppError
from app.models.operations import RestaurantProfile, RiderProfile
from app.models.user import UserRole


def list_restaurants(db: Session) -> list[RestaurantProfile]:
    return list(db.scalars(select(RestaurantProfile).order_by(RestaurantProfile.name)).all())


def update_restaurant(
    db: Session,
    actor: AuthenticatedUser,
    *,
    name: str | None,
    lat: float,
    lng: float,
) -> RestaurantProfile:
    if actor.role != UserRole.RESTAURANT.value:
        raise AppError(403, "FORBIDDEN", "Only a restaurant can update its location")
    profile = db.get(RestaurantProfile, actor.id)
    if profile is None:
        raise AppError(404, "NOT_FOUND", "Restaurant profile not found")
    if name:
        profile.name = name
    profile.lat = lat
    profile.lng = lng
    db.commit()
    db.refresh(profile)
    return profile


def get_rider_profile(db: Session, rider_id: int, actor: AuthenticatedUser) -> RiderProfile:
    if actor.role == UserRole.ADMIN.value or (actor.role == UserRole.RIDER.value and actor.id == rider_id):
        profile = db.get(RiderProfile, rider_id)
        if profile is None:
            raise AppError(404, "NOT_FOUND", "Rider profile not found")
        return profile
    raise AppError(403, "FORBIDDEN", "You cannot view this rider profile")


def update_rider_profile(
    db: Session,
    rider_id: int,
    actor: AuthenticatedUser,
    *,
    capacity: int | None,
    is_available: bool | None,
) -> RiderProfile:
    if actor.role == UserRole.RIDER.value and actor.id != rider_id:
        raise AppError(403, "FORBIDDEN", "You can only update your own profile")
    if actor.role not in {UserRole.RIDER.value, UserRole.ADMIN.value}:
        raise AppError(403, "FORBIDDEN", "Not allowed for your role")
    if capacity is not None and actor.role != UserRole.ADMIN.value:
        raise AppError(403, "FORBIDDEN", "Only an admin can change rider capacity")
    profile = db.get(RiderProfile, rider_id)
    if profile is None:
        raise AppError(404, "NOT_FOUND", "Rider profile not found")
    if capacity is not None:
        profile.capacity = capacity
    if is_available is not None:
        profile.is_available = is_available
    db.commit()
    db.refresh(profile)
    return profile
