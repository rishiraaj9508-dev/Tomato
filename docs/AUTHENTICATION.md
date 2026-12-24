# Authentication & Authorization (M1)

- **Password Hashing**: `argon2-cffi` (`PasswordHasher`). Login uses a dummy hash fallback on unknown emails to keep verification timing uniform.
- **JWT**: `PyJWT` (`HS256`) signed with `JWT_SECRET` from `.env`, containing `sub` (user ID), `role`, `iat`, and `exp`.
- **Dependencies** (`app/core/dependencies.py`):
  - `get_current_user`: extracts `Bearer` token, validates signature/expiry/claims, returns `AuthenticatedUser(id, role)` or raises `401 UNAUTHENTICATED`.
  - `require_role(*allowed_roles)`: checks `current_user.role in allowed_roles`, raising `403 FORBIDDEN` otherwise.
- **Security**: `password_hash` is never included in `UserResponse`. `admin` cannot be self-registered via `/api/auth/register`.
