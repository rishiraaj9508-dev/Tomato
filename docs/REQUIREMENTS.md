# Requirements (M1 & M2)

## M1: Authentication & Roles
- Roles: `customer`, `restaurant`, `rider`, `admin`.
- Argon2 password hashing; never store or return `password_hash`.
- JWT access tokens signed with `JWT_SECRET`; reject missing, expired, or malformed tokens with `401`.
- Role-based authorization returning `403` when authenticated role is not permitted.
- Client-supplied `admin` role rejected during registration (`422`).

## M2: Order State Machine & Idempotency
- Lifecycle: `PLACED -> ACCEPTED -> READY -> PICKED_UP -> DELIVERED`, plus `CANCELLED`.
- Illegal transitions return `409`.
- `ACCEPTED` requires `payment_status == 'PAID'` (`409` otherwise).
- `POST /api/orders` requires `Idempotency-Key` header; same key + same payload replays existing order (`200`), same key + different payload returns `409`.
- Row-level locking (`FOR UPDATE`) and DB transactions prevent concurrent invalid transitions.
- `GET /api/orders/{id}` and `POST /api/orders/{id}/status` enforce actor ownership and role permissions.
