# Database Schema (PostgreSQL / SQLAlchemy 2.x)

Managed via Alembic migrations in `alembic/versions/`.

## `users`
| Column | Type | Constraints |
|---|---|---|
| `id` | `BIGINT` | Primary Key |
| `email` | `VARCHAR(255)` | Unique, Not Null, Indexed |
| `password_hash` | `VARCHAR(255)` | Not Null |
| `role` | `VARCHAR(32)` | Not Null, `CHECK (role IN ('customer','restaurant','rider','admin'))` |
| `created_at` | `TIMESTAMPTZ` | Not Null, Default `now()` |

## `orders`
| Column | Type | Constraints |
|---|---|---|
| `id` | `BIGINT` | Primary Key |
| `customer_id` | `BIGINT` | FK `users.id`, Not Null, Indexed |
| `restaurant_id` | `BIGINT` | FK `users.id`, Not Null, Indexed |
| `rider_id` | `BIGINT` | FK `users.id`, Nullable, Indexed |
| `items` | `JSONB` | Not Null |
| `total` | `NUMERIC(10,2)` | Not Null, `CHECK (total >= 0)` |
| `status` | `VARCHAR(32)` | Not Null, Default `'PLACED'`, `CHECK` on valid statuses |
| `payment_status` | `VARCHAR(32)` | Not Null, Default `'PENDING'`, `CHECK` on `'PENDING','PAID','FAILED'` |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | Not Null, Default `now()` |
| `accepted_at`, `ready_at`, `picked_up_at`, `delivered_at`, `cancelled_at` | `TIMESTAMPTZ` | Nullable |

## `order_events`
Audit log of order transitions (`id`, `order_id` FK, `from_status`, `to_status`, `actor_id` FK, `created_at`).

## `idempotency_records`
Persistent idempotency store (`id`, `customer_id` FK, `idempotency_key`, `request_hash`, `order_id` FK, `created_at`) with `UNIQUE (customer_id, idempotency_key)` (`uq_idempotency_customer_key`).
