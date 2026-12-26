# Deployment Guide

## Docker Compose

```powershell
# Start PostgreSQL, Redis, FastAPI API, Dispatch Worker, and Frontend
docker compose up --build -d

# Check service status
docker compose ps

# View logs
docker compose logs -f api worker
```

### Services
- `postgres` (`postgres:16-alpine`) — Persistent volume `postgres_data`, `pg_isready` healthcheck.
- `redis` (`redis:7-alpine`) — `redis-cli ping` healthcheck.
- `api` — Runs `alembic upgrade head` then `uvicorn app.main:app --host 0.0.0.0 --port 8000` (OpenAPI at `/docs`).
- `worker` — Runs `python -m app.workers.dispatch_worker` (`restart: unless-stopped`).
- `frontend` — Nginx serving Vite/React build on port `5173`, proxying `/api/` and `/health` to `api:8000`.

## Local Development (Without Docker for API/Frontend)

```powershell
# Backend API
.venv\Scripts\uvicorn.exe app.main:app --reload

# Dispatch Worker (second terminal)
.venv\Scripts\python.exe -m app.workers.dispatch_worker

# Frontend Dev Server (third terminal)
cd frontend; npm run dev
```
