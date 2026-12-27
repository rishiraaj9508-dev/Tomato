from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.dependencies import AuthenticatedUser, get_current_user, get_db, require_role
from app.core.rate_limit import limiter
from app.models.user import UserRole
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse, status_code=201)
@limiter.limit("30/minute")
def register(request: Request, body: RegisterRequest, db: Session = Depends(get_db)) -> UserResponse:
    user = auth_service.register_user(
        db=db,
        email=body.email,
        password=body.password,
        role=body.role,
    )
    return UserResponse.model_validate(user)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("20/minute")
def login(request: Request, body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    _, token = auth_service.authenticate_user(
        db=db,
        email=body.email,
        password=body.password,
    )
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserResponse)
@limiter.limit("120/minute")
def me(
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    user = auth_service.get_user_by_id(db=db, user_id=current_user.id)
    return UserResponse.model_validate(user)


@router.get("/admin/ping")
def admin_ping(
    current_user: AuthenticatedUser = Depends(require_role(UserRole.ADMIN)),
) -> dict[str, str | int]:
    return {"status": "ok", "user_id": current_user.id, "role": current_user.role}
