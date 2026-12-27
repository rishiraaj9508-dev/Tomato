# Architecture — Tomato Live

## System Diagram

```
┌──────────────────────────────────────────────────────────────────────────┐
│                           Client Layer                                    │
│   Browser (React/Vite)              Mobile / curl / grader scripts       │
└────────────────────────┬─────────────────────────────────────────────────┘
                         │  HTTPS (REST + SSE)
┌────────────────────────▼─────────────────────────────────────────────────┐
│                     FastAPI (Uvicorn, async)                              │
│  /api/auth  /api/orders  /api/riders  /api/payments  /api/support        │
│  /api/tracking  /api/restaurants  /api/eval                              │
└──────┬────────────────────────────────────────┬───────────────────────────┘
       │  SQLAlchemy 2.x (psycopg3)             │  redis-py
┌──────▼──────────┐                   ┌─────────▼─────────────────────────┐
│   PostgreSQL 16 │                   │          Redis 7                   │
│                 │                   │  GEO (rider positions)             │
│  users          │                   │  Pub/Sub (SSE fan-out)             │
│  orders         │                   │  rider:online TTL keys (60 s)      │
│  order_events   │                   │  webhook_seen SET (replay guard)   │
│  idempotency_   │                   └───────────────────────────────────┘
│  records        │
│  rider_offers   │        ┌─────────────────────────────────────────────┐
│  dispatch_      │◄───────│      Dispatch Worker (separate process)     │
│  outbox         │        │  Polls dispatch_outbox every 500 ms         │
│  payments       │        │  Finds nearest online rider via Redis GEO   │
│  restaurant_    │        │  Creates rider_offer row (30 s TTL)         │
│  locations      │        │  Expires un-answered offers, retries        │
└─────────────────┘        └─────────────────────────────────────────────┘
```

## Module Tree

```
app/
├── main.py                   FastAPI app, CORS, rate-limit, exception handlers
├── api/
│   ├── router.py             /api prefix aggregation
│   └── v1/
│       ├── auth.py           M1 — register, login, me, admin/ping
│       ├── orders.py         M2 — create (idempotency), status, GET
│       ├── riders.py         M3/M4 — location, offers, accept
│       ├── tracking.py       M5 — SSE stream
│       ├── payments.py       M6 — webhook
│       ├── support.py        M7 — /ask
│       ├── restaurants.py    restaurant list / location
│       └── evaluation.py     eval/actors (EVAL_MODE gate)
├── core/
│   ├── config.py             Pydantic BaseSettings, validators
│   ├── security.py           Argon2 hash, PyJWT encode/decode
│   ├── dependencies.py       get_db, get_current_user, require_role
│   ├── exceptions.py         AppError + unified JSON envelope (all 4xx/429)
│   └── rate_limit.py         Shared slowapi Limiter instance
├── database/
│   ├── base.py               DeclarativeBase
│   └── session.py            Engine + sessionmaker factory
├── models/
│   ├── user.py               User, UserRole
│   ├── order.py              Order, OrderEvent, IdempotencyRecord
│   └── operations.py         DispatchOutbox, RiderOffer, Payment, RestaurantLocation
├── schemas/
│   ├── auth.py               Register/Login/Token/User schemas
│   ├── order.py              OrderCreate, OrderResponse, StatusUpdate
│   └── rider.py              LocationUpdate, OfferResponse
├── services/
│   ├── auth_service.py       Registration, login, JWT
│   ├── order_service.py      Transactional create + idempotency
│   ├── order_state_machine.py Pure transition table + role/payment rules
│   ├── dispatch_service.py   Outbox processing, offer creation, expiry, retry
│   ├── location_service.py   Redis GEO ZADD/GEORADIUS, stale-rider cleanup
│   ├── tracking_service.py   Redis Pub/Sub SSE generator, ETA calc
│   ├── payment_service.py    HMAC verify, replay guard, amount check
│   ├── support_service.py    LLM tool-calling, 5 tools, injection guard
│   ├── eta_service.py        Haversine distance → seconds
│   └── restaurant_service.py Restaurant location cache
├── workers/
│   ├── dispatch_worker.py    Standalone process — polls outbox loop
│   └── celery_app.py         Not used (documents the outbox choice)
├── integrations/
│   ├── llm_client.py         OpenAI-compatible chat completion
│   └── redis_client.py       Singleton redis.Redis instance
└── utils/
    ├── geo.py                Haversine formula
    └── responses.py          Shared response helpers
```

## Data Model

```
users           id PK | email UNIQUE | password_hash | role | created_at
orders          id PK | customer_id FK | restaurant_id FK | rider_id FK(null)
                | items JSONB | total NUMERIC | status | payment_status
                | idempotency_key | created_at | accepted_at | ready_at
                | picked_up_at | delivered_at
order_events    id PK | order_id FK | actor_id FK | from_status | to_status | ts
idempotency_    id PK | customer_id FK | key UNIQUE(customer_id,key)
records         | order_id FK | payload_hash | created_at
rider_offers    id PK | order_id FK | rider_id FK | status (PENDING/ACCEPTED/EXPIRED)
                | offered_at | expires_at | accepted_at
dispatch_       id PK | order_id FK UNIQUE | status (PENDING/CLAIMED/FAILED)
outbox          | attempt INT | available_at | locked_at | locked_by | last_error
payments        id PK | order_id FK | event_id UNIQUE | amount | status | received_at
restaurant_     id PK | restaurant_id FK UNIQUE | lat | lng | updated_at
locations
```

## Concurrency & Trade-offs

### Idempotency
**Choice**: Store `(customer_id, idempotency_key, payload_hash)` in a separate table with a DB-unique constraint. The hash detects body changes (returns `KEY_REUSED` 409).  
**Trade-off**: One extra round-trip per order creation. Chosen over Redis because idempotency records must survive a Redis restart without silent duplicate orders.

### Dispatch outbox
**Choice**: Write a `dispatch_outbox` row inside the same READY-transition transaction. A separate worker polls the table with `SELECT … FOR UPDATE SKIP LOCKED`.  
**Trade-off**: Polling adds ~500 ms latency vs. a push queue. Chosen over Celery/Redis queues because Render's free tier has no persistent Redis — the outbox survives Redis restarts. Polling is simpler to reason about under partial failures.

### Offer acceptance race
**Choice**: `SELECT … FOR UPDATE` on the `rider_offers` row; CAS-style update `WHERE status='PENDING'` returns 0 rows if already claimed.  
**Trade-off**: Row-level lock means only one accept can proceed at a time per offer. Under the 30 s TTL window this is negligible.

### No-eligible-rider retry
**Choice**: Uncapped exponential backoff (5 → 10 → 12 → 12 … s) stored in `available_at`. Hard-error ceiling (10 attempts) applies only to config failures (missing restaurant location).  
**Trade-off**: An order with no riders pings forever — ops must cancel it manually. Acceptable for a demo; production would add a maximum-age cancellation cron.

### SSE vs WebSocket
**Choice**: SSE (Server-Sent Events) over WebSocket.  
**Trade-off**: SSE is unidirectional (server→client only), simpler to implement, and works through HTTP/2 proxies without upgrade headers. WebSocket would be needed for bidirectional real-time (e.g., rider accepting an offer from the browser without polling). For read-only tracking, SSE is sufficient.

### Rate limiting
**Choice**: `slowapi` in-process token bucket keyed by remote IP.  
**Trade-off**: Resets on worker restart; not shared across multiple API instances. Sufficient for a single-instance Render deployment. Production would use Redis-backed limits.

### Redis single point of failure
If Redis is unavailable, location writes return `503 REDIS_UNAVAILABLE` (graceful), SSE falls back to polling DB state, and the dispatch worker retries the outbox row with `redis_unavailable` error (non-incrementing). The app stays running and recovers automatically when Redis comes back.
