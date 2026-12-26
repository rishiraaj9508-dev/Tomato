import logging
from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_postgres_url(url: str) -> str:
    """Ensure SQLAlchemy uses the psycopg (v3) driver for PostgreSQL URLs."""
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str
    TEST_DATABASE_URL: str | None = None
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_PREFIX: str = "tomato"
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60
    LOG_LEVEL: str = "INFO"

    # City defaults (New Delhi)
    CITY_LAT: float = 28.6139
    CITY_LNG: float = 77.2090

    # M3: Rider locations
    RIDER_STALE_SECONDS: int = 60
    RIDER_MAX_PING_AGE_SECONDS: int = 120

    # M4: Async dispatch
    DISPATCH_RADIUS_KM: float = 10.0
    OFFER_TTL_SECONDS: int = 30
    DEFAULT_RIDER_CAPACITY: int = 2
    DISPATCH_POLL_INTERVAL_SECONDS: float = 0.5
    DISPATCH_MAX_ATTEMPTS: int = 10
    DISPATCH_RETRY_SECONDS: int = 5
    DISPATCH_LOCK_SECONDS: int = 30

    # M5: Tracking & ETA
    ETA_SPEED_KMH: float = 25.0
    HEARTBEAT_SECONDS: int = 10

    # M6: Payment webhook
    PAYMENT_WEBHOOK_SECRET: str = "whsec_aiopen_r2_test"
    PAYMENT_WEBHOOK_TOLERANCE_SECONDS: int = 300
    ALLOW_DEMO_PAY: bool = False

    # M7: AI Support
    LLM_API_KEY: str | None = None
    LLM_API_BASE: str = "https://api.openai.com/v1"
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_TIMEOUT_SECONDS: float = 15.0
    PAYMENT_DELAY_SECONDS: int = 120
    PREP_DELAY_SECONDS: int = 600
    ASSIGN_DELAY_SECONDS: int = 180
    TRAVEL_DELAY_SECONDS: int = 900

    # Evaluation
    EVAL_MODE: bool = False

    @field_validator("DATABASE_URL")
    @classmethod
    def _normalize_db_url(cls, value: str) -> str:
        return normalize_postgres_url(value)

    @field_validator("TEST_DATABASE_URL")
    @classmethod
    def _normalize_test_db_url(cls, value: str | None) -> str | None:
        return normalize_postgres_url(value) if value else None

    @field_validator("JWT_SECRET")
    @classmethod
    def _validate_jwt_secret(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("JWT_SECRET must not be empty")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
