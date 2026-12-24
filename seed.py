import os
from app.core.config import configure_logging, get_settings
from app.database.session import get_session_factory
from app.services.auth_service import register_user


def main() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    admin_password = os.environ.get("ADMIN_PASSWORD")
    if not admin_password:
        raise SystemExit("ADMIN_PASSWORD environment variable is required")

    session_factory = get_session_factory()
    with session_factory() as db:
        register_user(db, "admin@example.com", admin_password, "admin")
    print("Seeded admin@example.com")


if __name__ == "__main__":
    main()
