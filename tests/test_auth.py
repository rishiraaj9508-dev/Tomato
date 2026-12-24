from datetime import timedelta
import uuid
import jwt
from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser, require_role
from app.core.security import create_access_token
from app.main import app
from app.models.user import UserRole
from app.services.auth_service import register_user

# Mount a test-only rider-protected route to verify role enforcement for M1
_test_router = APIRouter(prefix="/api/test-auth")


@_test_router.get("/rider-only")
def rider_only_route(user: AuthenticatedUser = Depends(require_role(UserRole.RIDER))):
    return {"id": user.id, "role": user.role}


app.include_router(_test_router)


def _create_account(db_session, role: str, password: str = "StrongPass123!") -> tuple[int, str]:
    email = f"{role}-{uuid.uuid4().hex}@example.com"
    user = register_user(db_session, email=email, password=password, role=role)
    return user.id, email


def test_successful_login(client, db_session):
    user_id, email = _create_account(db_session, "customer", "MySecretPass1!")
    res = client.post("/api/auth/login", json={"email": email, "password": "MySecretPass1!"})
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and len(body["access_token"]) > 20

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    assert me.json()["role"] == "customer"
    assert "password_hash" not in me.json()
    assert "password" not in me.json()


def test_invalid_credentials(client, db_session):
    _, email = _create_account(db_session, "customer", "CorrectPass123!")
    bad_pw = client.post("/api/auth/login", json={"email": email, "password": "WrongPassword!"})
    assert bad_pw.status_code == 401
    assert bad_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"

    bad_email = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "WrongPassword!"})
    assert bad_email.status_code == 401
    assert bad_email.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_expired_jwt(client, db_session):
    user_id, _ = _create_account(db_session, "customer")
    expired_token = create_access_token(
        user_id=user_id,
        role="customer",
        expires_delta=timedelta(seconds=-10),
    )
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHENTICATED"


def test_missing_jwt(client):
    res = client.get("/api/auth/me")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHENTICATED"


def test_invalid_jwt(client):
    bad_sig = jwt.encode(
        {"sub": "1", "role": "customer", "exp": 9999999999},
        "wrong-secret-key-not-matching-server",
        algorithm="HS256",
    )
    for token in ["not-a-jwt", bad_sig]:
        res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 401
        assert res.json()["error"]["code"] == "UNAUTHENTICATED"


def test_customer_accessing_rider_only_route(client, db_session):
    _, email = _create_account(db_session, "customer", "CustomerPass1!")
    token = client.post("/api/auth/login", json={"email": email, "password": "CustomerPass1!"}).json()["access_token"]
    res = client.get("/api/test-auth/rider-only", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


def test_admin_authorization(client, db_session):
    _, cust_email = _create_account(db_session, "customer", "CustPass123!")
    _, admin_email = _create_account(db_session, "admin", "AdminPass123!")

    cust_token = client.post("/api/auth/login", json={"email": cust_email, "password": "CustPass123!"}).json()["access_token"]
    admin_token = client.post("/api/auth/login", json={"email": admin_email, "password": "AdminPass123!"}).json()["access_token"]

    denied = client.get("/api/auth/admin/ping", headers={"Authorization": f"Bearer {cust_token}"})
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    allowed = client.get("/api/auth/admin/ping", headers={"Authorization": f"Bearer {admin_token}"})
    assert allowed.status_code == 200
    assert allowed.json()["role"] == "admin"


def test_password_hashes_not_exposed_and_client_cannot_self_register_admin(client):
    reg = client.post(
        "/api/auth/register",
        json={"email": f"{uuid.uuid4().hex}@example.com", "password": "Password123!", "role": "restaurant"},
    )
    assert reg.status_code == 201
    data = reg.json()
    assert "password_hash" not in data
    assert "password" not in data
    assert data["role"] == "restaurant"

    admin_reg = client.post(
        "/api/auth/register",
        json={"email": f"{uuid.uuid4().hex}@example.com", "password": "Password123!", "role": "admin"},
    )
    assert admin_reg.status_code == 422
    assert admin_reg.json()["error"]["code"] == "VALIDATION_ERROR"
