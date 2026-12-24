# Architecture — Tomato Live Backend

## Layered Structure

```text
app/
├── main.py                  # FastAPI app, lifespan, exception handlers, router mount
├── api/
│   ├── router.py            # /api prefix router aggregation
│   └── v1/
│       ├── auth.py          # Thin HTTP handlers for M1 auth
│       └── orders.py        # Thin HTTP handlers for M2 orders
├── core/
│   ├── config.py            # Pydantic BaseSettings (.env) & logging configuration
│   ├── security.py          # Argon2 password hashing & PyJWT encode/decode
│   ├── dependencies.py      # get_db, get_current_user, require_role
│   └── exceptions.py        # AppError & unified JSON error responses
├── database/
│   ├── base.py              # SQLAlchemy 2.x DeclarativeBase
│   └── session.py           # Engine, sessionmaker, get_db generator
├── models/
│   ├── user.py              # User ORM model & UserRole enum
│   └── order.py             # Order, OrderEvent, IdempotencyRecord ORM models
├── schemas/
│   ├── auth.py              # Auth request/response Pydantic schemas
│   └── order.py             # Order request/response Pydantic schemas
└── services/
    ├── auth_service.py      # User registration & authentication business logic
    ├── order_service.py     # Transactional order creation, idempotency, locking
    └── order_state_machine.py # Pure state transition & role/payment rules
```

## Key Design Principles
1. **Thin Routes, Service-Layer Logic**: Route handlers parse HTTP inputs, inject dependencies (`get_db`, `get_current_user`, `require_role`), and delegate to `app/services/`.
2. **SQLAlchemy 2.x + Alembic**: Declarative typed models with database-level `CHECK` and `UNIQUE` constraints, versioned via Alembic migrations.
3. **Concurrency Safety**:
   - **Order creation**: Uses a unique constraint on `(customer_id, idempotency_key)` in `idempotency_records` within a single transaction to prevent duplicate orders under concurrent retries.
   - **State transitions**: Acquires a row-level lock (`SELECT ... FOR UPDATE`) before validating ownership, payment status, and legal transitions.
4. **Unified Error Format**: All errors (`AppError`, `RequestValidationError`, `HTTPException`) return `{"error": {"code": "...", "message": "..."}}`.
