import os, time
from typing import Literal
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from psycopg.errors import UniqueViolation
from .db import pool
from .errors import AppError

SECRET = os.environ["JWT_SECRET"]
ph = PasswordHasher()
DUMMY_HASH = ph.hash("not-a-real-password")
bearer = HTTPBearer(auto_error=False)
router = APIRouter(prefix="/auth")

class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class Signup(Credentials):
    role: Literal["customer", "restaurant", "rider"]  # never admin

def create_user(email: str, password: str, role: str) -> int:
    with pool.connection() as conn:
        return conn.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (%s,%s,%s) RETURNING id",
            (email.strip().lower(), ph.hash(password), role)).fetchone()["id"]

@router.post("/register", status_code=201)
def register(body: Signup):
    try:
        return {"id": create_user(body.email, body.password, body.role)}
    except UniqueViolation:
        raise AppError(409, "EMAIL_TAKEN", "Email already registered")

@router.post("/login")
def login(body: Credentials):
    with pool.connection() as conn:
        user = conn.execute("SELECT * FROM users WHERE email=%s",
                            (body.email.strip().lower(),)).fetchone()
    try:
        ph.verify(user["password_hash"] if user else DUMMY_HASH, body.password)
        ok = user is not None
    except VerifyMismatchError:
        ok = False
    if not ok:
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid email or password")
    token = jwt.encode({"sub": str(user["id"]), "role": user["role"],
                        "exp": int(time.time()) + 3600}, SECRET, algorithm="HS256")
    return {"token": token}

def require_role(*roles):
    def check(creds: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if not creds:
            raise AppError(401, "UNAUTHENTICATED", "Token required")
        try:
            data = jwt.decode(creds.credentials, SECRET, algorithms=["HS256"],
                              options={"require": ["exp", "sub"]})
        except jwt.InvalidTokenError:
            raise AppError(401, "UNAUTHENTICATED", "Invalid or expired token")
        if data.get("role") not in roles:
            raise AppError(403, "FORBIDDEN", "Not allowed for your role")
        return {"id": int(data["sub"]), "role": data["role"]}
    return check
