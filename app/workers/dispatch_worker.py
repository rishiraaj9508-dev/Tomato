import logging
import time

from app.core.config import configure_logging, get_settings
from app.database.session import get_session_factory
from app.services import location_service
from app.services.dispatch_service import expire_offers, process_available

logger = logging.getLogger(__name__)


def run_once() -> tuple[int, int, int]:
    factory = get_session_factory()
    with factory() as db:
        offered = process_available(db, worker_id="dispatch-worker")
    with factory() as db:
        expired = expire_offers(db)
    removed = location_service.cleanup_stale_riders()
    return offered, expired, removed


def main() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    logger.info("dispatch worker started")
    while True:
        try:
            offered, expired, removed = run_once()
            if offered or expired or removed:
                logger.info(
                    "dispatch cycle offers=%s expired=%s stale_removed=%s",
                    offered,
                    expired,
                    removed,
                )
            else:
                time.sleep(0.5)
        except KeyboardInterrupt:
            logger.info("dispatch worker stopped")
            return
        except Exception:
            logger.exception("dispatch worker loop error")
            time.sleep(1)


if __name__ == "__main__":
    main()
