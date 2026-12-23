#!/usr/bin/env python3
"""Create the Tomato Live folder structure safely.

Run this from the project root (food/):
    python scaffold.py --dry-run
    python scaffold.py

Optional file moves (review imports afterwards):
    python scaffold.py --move-existing

The script never moves or deletes app/venv and never overwrites existing files.
"""
from pathlib import Path
import argparse
import shutil

DIRECTORIES = [
    "app/core",
    "app/database",
    "app/models",
    "app/schemas",
    "app/api/v1",
    "app/services",
    "app/workers",
    "app/integrations",
    "app/utils",
    "alembic/versions",
    "scripts",
]

PACKAGE_DIRS = [
    "app", "app/core", "app/database", "app/models", "app/schemas",
    "app/api", "app/api/v1", "app/services", "app/workers",
    "app/integrations", "app/utils", "scripts",
]

STARTER_FILES = [
    "app/core/config.py",
    "app/core/security.py",
    "app/core/dependencies.py",
    "app/core/exceptions.py",
    "app/database/session.py",
    "app/database/base.py",
    "app/api/router.py",
    "app/api/v1/auth.py",
    "app/api/v1/orders.py",
    "app/api/v1/riders.py",
    "app/api/v1/payments.py",
    "app/api/v1/tracking.py",
    "app/api/v1/support.py",
    "app/api/v1/evaluation.py",
    "app/services/order_service.py",
    "app/services/order_state_machine.py",
    "app/services/location_service.py",
    "app/services/dispatch_service.py",
    "app/services/payment_service.py",
    "app/services/tracking_service.py",
    "app/services/eta_service.py",
    "app/services/support_service.py",
    "app/workers/celery_app.py",
    "app/workers/dispatch_worker.py",
    "app/integrations/redis_client.py",
    "app/integrations/llm_client.py",
    "app/utils/geo.py",
    "app/utils/responses.py",
    "scripts/create_eval_actors.py",
    "scripts/simulate_orders.py",
    "tests/conftest.py",
    "tests/test_auth.py",
    "tests/test_orders.py",
    "tests/test_state_machine.py",
    "tests/test_locations.py",
    "tests/test_dispatch.py",
    "tests/test_dispatch_races.py",
    "tests/test_payments.py",
    "tests/test_tracking.py",
    "tests/test_support.py",
]

MOVE_MAP = {
    "app/auth.py": "app/api/v1/auth.py",
    "app/db.py": "app/database/session.py",
    "app/errors.py": "app/core/exceptions.py",
    "app/orders.py": "app/api/v1/orders.py",
}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--move-existing", action="store_true")
    args = parser.parse_args()
    root = Path.cwd()

    if not (root / "app").is_dir() or not (root / "requirements.txt").exists():
        raise SystemExit(
            "Run this script from the food project root: the folder containing app/ and requirements.txt."
        )

    def create_dir(rel):
        p = root / rel
        if not p.exists():
            print(f"CREATE DIR  {rel}")
            if not args.dry_run:
                p.mkdir(parents=True, exist_ok=True)
        else:
            print(f"EXISTS      {rel}")

    def create_file(rel):
        p = root / rel
        if not p.exists():
            print(f"CREATE FILE {rel}")
            if not args.dry_run:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
        else:
            print(f"KEEP        {rel} (already exists)")

    for rel in DIRECTORIES:
        create_dir(rel)

    for rel in PACKAGE_DIRS:
        create_file(f"{rel}/__init__.py")

    if args.move_existing:
        for src_rel, dst_rel in MOVE_MAP.items():
            src, dst = root / src_rel, root / dst_rel
            if not src.exists():
                print(f"SKIP        {src_rel} (not found)")
            elif dst.exists():
                print(f"SKIP        {dst_rel} (destination already exists)")
            else:
                print(f"MOVE        {src_rel} -> {dst_rel}")
                if not args.dry_run:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src), str(dst))

    for rel in STARTER_FILES:
        create_file(rel)

    print("\nDone. Existing files were not overwritten.")
    print("Your app/venv, schema.sql, seed.py, README.md and DECISIONS.md are untouched.")
    if args.move_existing:
        print("IMPORTANT: Update Python imports after moving existing modules.")
    else:
        print("Existing auth.py/db.py/errors.py/orders.py were left in place.")
        print("Move them later only after reviewing imports.")

if __name__ == "__main__":
    main()
