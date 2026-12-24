import logging
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User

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
