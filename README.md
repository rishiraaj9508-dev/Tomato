# Tomato Live — M1–M7

**Live URLs**
- Backend API: https://tomato-api-t80w.onrender.com
- API Docs:    https://tomato-api-t80w.onrender.com/docs
- Frontend:    https://tomato-live-liart.vercel.app

Full-stack food delivery backend and operations console built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.x**, **Alembic**, **Redis GEO & Pub/Sub**, **Server-Sent Events (SSE)**, **PyJWT**, **Argon2**, and **React + Vite**.

## Feature Status

| ID | Feature | Status |
|----|---------|--------|
| M1 | Auth & RBAC | PASS |
| M2 | Order state machine & idempotency | PASS |
| M3 | Rider location (Redis GEO, 60 s offline) | PASS |
| M4 | Async dispatch worker (outbox, 30 s offer TTL) | PASS |
| M5 | SSE tracking & ETA | PASS |
| M6 | Signed payment webhook (HMAC-SHA256, replay protection) | PASS |
| M7 | AI customer support (tool-grounded, injection-safe) | PASS |
| Bonus | Rate limiting (slowapi) | PASS |
| Bonus | Batching / surge pricing | NOT IMPLEMENTED |
- **M1**: Authentication & RBAC (`customer`, `restaurant`, `rider`, `admin`).
- **M2**: Order state machine with idempotency, payment gate, and cancel rules.
- **M3**: Rider location via Redis GEO, stale-rider cleanup after 60 s.
- **M4**: Async dispatch via PostgreSQL outbox pattern; 30 s offer TTL; sequential fallback; row-locked accept.
- **M5**: SSE order tracking with Redis Pub/Sub, `Last-Event-ID` replay, heartbeats, Haversine ETA.
- **M6**: HMAC-SHA256 signed webhook, timestamp tolerance (300 s), replay protection, amount validation.
- **M7**: Tool-grounded AI support via `gpt-4o-mini`; five backend tools; prompt-injection safe.
- **Dispatch retry**: Unlimited retries when no eligible rider exists (capped exponential backoff 5→12 s). Hard-error ceiling (10) applies only to config failures.
- **Rate limiting**: 200 req/min default, 120/min on `/me`, 20/min on `/login` (slowapi).
- **Evaluation**: `POST /api/eval/actors` gated by `EVAL_MODE=true`; `scripts/simulate_orders.py`.

## Test Logins

These accounts exist after running `python seed.py` and are safe to use in development and grader runs.

| Role | Email | Password | Notes |
|---|---|---|---|
| **admin** | `admin@example.com` | `Mait@2005` | Seeded by `seed.py`. Can cancel any order, access `GET /api/auth/admin/ping`. |
| **customer** | register via `POST /api/auth/register` | any | Role `"customer"`. Creates orders. |
| **restaurant** | register via `POST /api/auth/register` | any | Role `"restaurant"`. Accepts/rejects orders. |
| **rider** | register via `POST /api/auth/register` | any | Role `"rider"`. Posts location, accepts offers. |

Use `POST /api/eval/actors` (requires `EVAL_MODE=true` in `.env`) to provision a full set of test actors with tokens in one call:

```json
POST /api/eval/actors
{
  "riders": 10,
  "restaurants": 3,
  "customers": 20,
  "near": { "lat": 28.6139, "lng": 77.2090 },
  "rider_capacity": 2
}
```

## AI Usage Log

| Feature | Model | Prompt strategy |
|---|---|---|
| M7 Customer support | `gpt-4o-mini` (OpenAI-compatible) | System prompt enforces tool-only grounding; five tools: `get_order_status`, `get_rider_location`, `get_order_eta`, `get_order_events`, `classify_delay_reason`. Answers sourced exclusively from tool responses — no free-form fabrication. |

Set `LLM_API_KEY` in `.env` to enable live LLM calls. Without it, support falls back to a template response with `grounded: true` for the structural fields.

## Setup & Run (Windows PowerShell)

```powershell
# 1. Copy environment template and fill in values
Copy-Item .env.example .env

# 2. Install Python dependencies & run migrations
uv sync
.venv\Scripts\alembic.exe upgrade head

# 3. Start API, Dispatch Worker, and Frontend
.venv\Scripts\uvicorn.exe app.main:app --reload
.venv\Scripts\python.exe -m app.workers.dispatch_worker
cd frontend; npm install; npm run dev
```

Or run the entire stack with Docker Compose:
```powershell
docker compose up --build -d
```

- API OpenAPI Docs: `http://127.0.0.1:8000/docs`
- Frontend UI: `http://127.0.0.1:5173`

## Key API Endpoints
- `GET /health`
- `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/auth/admin/ping`
- `GET /api/restaurants`
- `POST /api/orders`, `GET /api/orders/{id}`, `POST /api/orders/{id}/status`, `GET /api/orders/{id}/track`
- `POST /api/riders/{id}/location`, `GET /api/riders/{id}/location`, `GET /api/riders/{id}/offers`, `POST /api/riders/{id}/offers/{offerId}/accept`
- `POST /api/payments/webhook`
- `POST /api/support/ask`
- `POST /api/eval/actors` (when `EVAL_MODE=true`)

## Running Tests & Simulator

```powershell
# Full pytest suite (PostgreSQL + Redis)
.venv\Scripts\python.exe -m pytest -v

# 100-rider / 250-order dispatch benchmark
.venv\Scripts\python.exe -m scripts.simulate_orders --riders 100 --orders 250 --capacity 3
```
