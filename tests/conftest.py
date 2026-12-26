import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings, normalize_postgres_url
from app.database.base import Base
from app.database.session import get_db
from app.main import app


def _resolve_test_database_url() -> str:
    env_test_url = os.environ.get("TEST_DATABASE_URL")
    if env_test_url:
        return normalize_postgres_url(env_test_url)
    env_db_url = os.environ.get("DATABASE_URL")
    if env_db_url:
        return normalize_postgres_url(env_db_url)
    settings = get_settings()
    return settings.TEST_DATABASE_URL or settings.DATABASE_URL


@pytest.fixture(scope="session")
def test_engine():
    os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")
    get_settings.cache_clear()
    db_url = _resolve_test_database_url()
    engine = create_engine(db_url, pool_pre_ping=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="session")
def session_factory(test_engine):
    return sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )


@pytest.fixture(autouse=True)
def clean_database(test_engine):
    yield
    with test_engine.begin() as conn:
        table_names = [table.name for table in reversed(Base.metadata.sorted_tables)]
        if table_names:
            conn.execute(text(f"TRUNCATE TABLE {', '.join(table_names)} RESTART IDENTITY CASCADE"))
    try:
        from app.integrations.redis_client import get_redis, key
        r = get_redis()
        keys = r.keys(key("*"))
        if keys:
            r.delete(*keys)
    except Exception:
        pass


@pytest.fixture()
def db_session(session_factory):
    with session_factory() as session:
        yield session


@pytest.fixture()
def client(session_factory):
    def _override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
