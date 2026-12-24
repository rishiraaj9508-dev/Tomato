# Architectural Decisions

| Chose | Rejected | Rationale | Where |
|---|---|---|---|
| FastAPI modular monolith | Microservices | Single deployable keeps M1–M2 simple and transactional | `app/main.py` |
| SQLAlchemy 2.x + Alembic | Raw SQL / `schema.sql` at startup | Versioned schema migrations, typed models, clean transaction control | `app/database/`, `alembic/` |
| Argon2 (`argon2-cffi`) + dummy hash | Plaintext / bcrypt / fast hashes | Memory-hard hashing and constant-time login failure behavior | `app/core/security.py` |
| Stateless PyJWT (`HS256`) | Server-side sessions | Clean `sub` + `role` claims verified on every request | `app/core/security.py` |
| `idempotency_records` table + `UNIQUE (customer_id, idempotency_key)` | Check-then-insert | Atomic DB constraint prevents race conditions; stores `request_hash` for `409` detection | `app/models/order.py`, `app/services/order_service.py` |
| `SELECT ... FOR UPDATE` + pure state machine | Optimistic read-check-write without lock | Prevents concurrent status updates from producing illegal transitions | `app/services/order_service.py`, `app/services/order_state_machine.py` |
| Separate `payment_status` column | Mixing payment into order `status` | Keeps payment lifecycle decoupled while enforcing `PAID` before `ACCEPTED` | `app/models/order.py` |
| Cancel: `PLACED`/`ACCEPTED` by customer/restaurant/admin; `READY` admin-only | Cancel at any stage | Prevents uncoordinated cancellation once food is ready or picked up | `app/services/order_state_machine.py` |
