from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.middleware import SlowAPIMiddleware

from app.api.router import api_router
from app.core import exceptions
from app.core.config import configure_logging, get_settings
from app.core.rate_limit import limiter
from app.database.session import get_engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    yield
    get_engine().dispose()


app = FastAPI(title="Tomato Live API", lifespan=lifespan)

# Rate limiting — keyed by remote IP.
# Per-route limits are set via @limiter.limit(...) decorators.
# Default fallback: 200 req/minute per IP.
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

# install() registers handlers for AppError, 422, HTTPException, and 429
exceptions.install(app)
app.include_router(api_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
