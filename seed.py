"""Seed script — creates the admin user if it does not exist, or resets the
password if it does.  Safe to run multiple times.

Usage:
    ADMIN_PASSWORD=your-password python seed.py
"""
import os

from argon2 import PasswordHasher

from app.core.config import configure_logging, get_settings
from app.database.session import get_session_factory
from app.models.user import User
from sqlalchemy import select


def main() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    admin_password = os.environ.get("ADMIN_PASSWORD") or getattr(settings, "ADMIN_PASSWORD", None)
    if not admin_password:
        raise SystemExit("ADMIN_PASSWORD environment variable is required")

    ph = PasswordHasher()
    session_factory = get_session_factory()
    with session_factory() as db:
        existing = db.scalar(select(User).where(User.email == "admin@example.com"))
        if existing:
            existing.password_hash = ph.hash(admin_password)
            db.commit()
            print(f"Updated password for existing admin@example.com (id={existing.id})")
        else:
            admin = User(
                email="admin@example.com",
                password_hash=ph.hash(admin_password),
                role="admin",
            )
            db.add(admin)
            db.commit()
            db.refresh(admin)
            print(f"Created admin@example.com (id={admin.id})")


if __name__ == "__main__":
    main()
