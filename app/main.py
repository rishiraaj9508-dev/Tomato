from contextlib import asynccontextmanager
from fastapi import FastAPI
from . import auth, errors, orders
from .db import init_db, pool

@asynccontextmanager
async def lifespan(_):
    init_db()
    yield
    pool.close()

app = FastAPI(lifespan=lifespan)
errors.install(app)
app.include_router(auth.router)
app.include_router(orders.router)
