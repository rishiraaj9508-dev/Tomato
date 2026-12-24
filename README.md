# Tomato Live Backend (M1 + M2)

Food delivery backend built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.x**, **Alembic**, **Pydantic v2**, **PyJWT**, and **Argon2**.

## Implemented Scope
- **M1**: Authentication & role-based access control (`customer`, `restaurant`, `rider`, `admin`).
- **M2**: Order creation with persistent PostgreSQL idempotency (`Idempotency-Key`) and concurrency-safe order state machine (`PLACED -> ACCEPTED -> READY -> PICKED_UP -> DELIVERED`, plus `CANCELLED`).

## Setup (Windows PowerShell)

```powershell
# 1. Copy environment template and fill in your PostgreSQL & JWT values
Copy-Item .env.example .env

# 2. Install dependencies into .venv
uv sync

# 3. Run Alembic migrations
.venv\Scripts\alembic.exe upgrade head

# 4. Seed initial admin account
$env:ADMIN_PASSWORD="YourStrongAdminPassword"
.venv\Scripts\python.exe seed.py

# 5. Start the API server
.venv\Scripts\uvicorn.exe app.main:app --reload
```

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

## API Endpoints

### Health
- `GET /health` — Service health check.

### Authentication (M1)
- `POST /api/auth/register` — Register a `customer`, `restaurant`, or `rider` account (`admin` self-registration is rejected with `422`).
- `POST /api/auth/login` — Authenticate with email + password and receive a JWT `access_token`.
- `GET /api/auth/me` — Return the authenticated user's profile (requires `Bearer` token; never exposes `password_hash`).
- `GET /api/auth/admin/ping` — Admin-only protected endpoint (`403` for non-admin roles).

### Orders (M2)
- `POST /api/orders` — Create a new order (`customer` role required, `Idempotency-Key` header required). Returns `201` on creation, `200` on idempotent replay, `409` if the key is reused with a different payload.
- `GET /api/orders/{id}` — Fetch order details (restricted to order owner customer/restaurant/assigned rider or `admin`; `403` otherwise).
- `POST /api/orders/{id}/status` — Transition order status (`{"status": "..."}`) with role, ownership, payment (`PAID` required for `ACCEPTED`), and state-machine validation (`409` on illegal transitions).

## Running Tests

```powershell
.venv\Scripts\python.exe -m pytest -v
```

> Uses `TEST_DATABASE_URL` from `.env` (falling back to `DATABASE_URL` if unset). Tables are created and truncated between tests.
