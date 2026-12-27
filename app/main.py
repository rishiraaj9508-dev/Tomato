import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.middleware import SlowAPIMiddleware

from app.api.router import api_router
from app.core import exceptions
from app.core.config import configure_logging, get_settings
from app.core.rate_limit import limiter
from app.database.session import get_engine

logger = logging.getLogger(__name__)


def _start_dispatch_worker() -> None:
    """Run the dispatch worker in a background daemon thread.

    Using a daemon thread means it dies automatically when the process exits,
    so there is no cleanup needed.  This guarantees the worker runs on every
    deployment without requiring a separate Render service.
    """
    try:
        from app.workers.dispatch_worker import main as worker_main
        t = threading.Thread(target=worker_main, name="dispatch-worker", daemon=True)
        t.start()
        logger.info("dispatch worker thread started (tid=%s)", t.ident)
    except Exception:
        logger.exception("failed to start dispatch worker thread")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    _start_dispatch_worker()
    yield
    get_engine().dispose()


app = FastAPI(title="Tomato Live API", lifespan=lifespan)

# Rate limiting — keyed by real client IP (reads X-Forwarded-For on Render).
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://tomato-live-liart.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registers handlers for AppError, 422, HTTPException, and 429
exceptions.install(app)
app.include_router(api_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
