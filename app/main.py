from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.api.router import api_router
from app.core import exceptions
from app.core.config import configure_logging, get_settings
from app.database.session import get_engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    yield
    get_engine().dispose()


app = FastAPI(title="Tomato Live API", lifespan=lifespan)
exceptions.install(app)
app.include_router(api_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
