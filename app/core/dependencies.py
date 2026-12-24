from dataclasses import dataclass
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.database.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    id: int
    role: str


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    if creds is None or not creds.credentials:
        raise AppError(401, "UNAUTHENTICATED", "Authentication token required")
    claims = decode_access_token(creds.credentials)
    return AuthenticatedUser(id=claims["id"], role=claims["role"])


def require_role(*allowed_roles: str):
    def role_dependency(
        current_user: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if current_user.role not in allowed_roles:
            raise AppError(403, "FORBIDDEN", "Not allowed for your role")
        return current_user

    return role_dependency


__all__ = ["AuthenticatedUser", "get_current_user", "get_db", "require_role"]
