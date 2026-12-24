from datetime import UTC, datetime, timedelta
from typing import Any
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.user import UserRole

_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("not-a-real-password-placeholder")
_VALID_ROLES = {role.value for role in UserRole}


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Verify password in near-constant time even when user does not exist."""
    target_hash = password_hash if password_hash is not None else _DUMMY_HASH
    try:
        _ph.verify(target_hash, password)
        return password_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(
    user_id: int,
    role: str,
    expires_delta: timedelta | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    )
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Invalid or expired token") from exc

    sub = payload.get("sub")
    role = payload.get("role")
    if not sub or role not in _VALID_ROLES:
        raise AppError(401, "UNAUTHENTICATED", "Invalid token payload")

    try:
        user_id = int(sub)
    except (TypeError, ValueError) as exc:
        raise AppError(401, "UNAUTHENTICATED", "Invalid token subject") from exc

    return {"id": user_id, "role": role}
