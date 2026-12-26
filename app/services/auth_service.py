import logging
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import create_access_token, hash_password, verify_password
from app.models.operations import RestaurantProfile, RiderProfile
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)


def register_user(db: Session, email: str, password: str, role: str) -> User:
    normalized_email = email.strip().lower()
    user = User(
        email=normalized_email,
        password_hash=hash_password(password),
        role=role,
    )
    db.add(user)
    try:
        db.flush()
        settings = get_settings()
        if role == UserRole.RIDER.value:
            db.add(RiderProfile(user_id=user.id, capacity=settings.DEFAULT_RIDER_CAPACITY))
        elif role == UserRole.RESTAURANT.value:
            local = normalized_email.split("@", 1)[0]
            db.add(
                RestaurantProfile(
                    user_id=user.id,
                    name=local.replace(".", " ").title() or "Restaurant",
                    lat=settings.CITY_LAT,
                    lng=settings.CITY_LNG,
                )
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "EMAIL_TAKEN", "Email already registered") from exc
    db.refresh(user)
    logger.info("Registered user id=%s role=%s", user.id, user.role)
    return user


def authenticate_user(db: Session, email: str, password: str) -> tuple[User, str]:
    normalized_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if not verify_password(password, user.password_hash if user else None):
        logger.warning("Failed login attempt for email=%s", normalized_email)
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid email or password")

    assert user is not None
    token = create_access_token(user_id=user.id, role=user.role)
    logger.info("Authenticated user id=%s role=%s", user.id, user.role)
    return user, token


def get_user_by_id(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AppError(401, "UNAUTHENTICATED", "User no longer exists")
    return user
