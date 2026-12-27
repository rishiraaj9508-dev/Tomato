from contextlib import asynccontextmanager
import logging
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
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


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.post("/internal/cleanup-test-orders")
def cleanup_test_orders() -> dict:
    """Cancel all non-final orders and clear their offers/outbox rows.
    Only available when EVAL_MODE=true. Used once after load tests to reset state.
    """
    from app.core.config import get_settings as _gs
    if not _gs().EVAL_MODE:
        from fastapi import HTTPException
        raise HTTPException(status_code=404)

    from datetime import UTC, datetime as _dt
    from sqlalchemy import select as _sel
    from app.database.session import get_session_factory
    from app.models.operations import DispatchOutbox, OutboxStatus, RiderOffer, OfferStatus
    from app.models.order import Order, OrderStatus

    NON_FINAL = {OrderStatus.PLACED.value, OrderStatus.ACCEPTED.value,
                 OrderStatus.READY.value, OrderStatus.PICKED_UP.value}

    factory = get_session_factory()
    cancelled = offers_cleared = outbox_cleared = 0
    now = _dt.now(UTC)

    with factory() as db:
        orders = db.scalars(_sel(Order).where(Order.status.in_(NON_FINAL))).all()
        for order in orders:
            oid = order.id
            for offer in db.scalars(_sel(RiderOffer).where(
                RiderOffer.order_id == oid,
                RiderOffer.status == OfferStatus.PENDING.value,
            )).all():
                offer.status = OfferStatus.CANCELLED.value
                offer.resolved_at = now
                offers_cleared += 1
            for row in db.scalars(_sel(DispatchOutbox).where(
                DispatchOutbox.order_id == oid,
                DispatchOutbox.status.in_([OutboxStatus.PENDING.value, OutboxStatus.PROCESSING.value]),
            )).all():
                row.status = OutboxStatus.DONE.value
                row.last_error = "cleanup"
                row.locked_at = None
                row.locked_by = None
                outbox_cleared += 1
            order.status = OrderStatus.CANCELLED.value
            order.cancelled_at = now
            order.updated_at = now
            cancelled += 1
        db.commit()

    return {"cancelled": cancelled, "offers_cleared": offers_cleared, "outbox_cleared": outbox_cleared}
