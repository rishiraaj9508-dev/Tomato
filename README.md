# Tomato Live Backend & Frontend (M1–M7)

Full-stack food delivery backend and operations console built with **FastAPI**, **PostgreSQL**, **SQLAlchemy 2.x**, **Alembic**, **Redis GEO & Pub/Sub**, **Server-Sent Events (SSE)**, **PyJWT**, **Argon2**, and **React + Vite**.

## Implemented Scope
- **M1**: Authentication & role-based access control (`customer`, `restaurant`, `rider`, `admin`).
- **M2**: Order creation with persistent PostgreSQL idempotency (`Idempotency-Key`) and concurrency-safe order state machine (`PLACED -> ACCEPTED -> READY -> PICKED_UP -> DELIVERED`, plus `CANCELLED`).
- **M3**: Rider location ingestion (`POST /api/riders/{id}/location`) using Redis GEO with 60s offline TTL and stale-rider cleanup.
- **M4**: Asynchronous rider dispatch via PostgreSQL `dispatch_outbox`, worker (`app.workers.dispatch_worker`), 30s offer TTL, sequential fallback, and row-locked offer acceptance.
- **M5**: Real-time order tracking over SSE (`GET /api/orders/{id}/track`) with Redis Pub/Sub, `Last-Event-ID` replay, heartbeats, and Haversine ETA.
- **M6**: Signed payment webhook (`POST /api/payments/webhook`) with constant-time HMAC-SHA256 verification, replay protection, and amount validation.
- **M7**: Grounded AI customer support (`POST /api/support/ask`) using backend tool calling, strict JWT ownership, and delay classification.
- **Evaluation & Simulator**: `POST /api/eval/actors` (gated by `EVAL_MODE`) and `scripts/simulate_orders.py` (100 riders, 250 orders).
- **Frontend**: React + Vite multi-role console in `frontend/`.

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
