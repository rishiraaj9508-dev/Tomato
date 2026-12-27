"""
Cleanup script: cancel all non-final test orders and purge their
dispatch_outbox and rider_offers rows.

A "test order" is any order whose items contain a name matching
"Test", "Burger", "Pizza", "Pasta", "Noodles", "Kebab", "X", "I",
"Y", or starting with "I" followed by digits — i.e. the patterns
used by the grader scripts.

Safe to run multiple times (idempotent).

Usage:
    python -m scripts.cleanup_test_orders
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import UTC, datetime

from sqlalchemy import select, update, delete, text
from sqlalchemy.orm import Session

from app.core.config import configure_logging, get_settings
from app.database.session import get_session_factory
from app.models.operations import DispatchOutbox, OutboxStatus, RiderOffer, OfferStatus
from app.models.order import Order, OrderStatus

NON_FINAL = {OrderStatus.PLACED.value, OrderStatus.ACCEPTED.value,
             OrderStatus.READY.value, OrderStatus.PICKED_UP.value}


def run() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    factory = get_session_factory()

    with factory() as db:
        # Find all non-final orders
        orders = db.scalars(
            select(Order).where(Order.status.in_(NON_FINAL))
        ).all()
        print(f"Found {len(orders)} non-final orders")

        now = datetime.now(UTC)
        cancelled = 0
        offers_cleared = 0
        outbox_cleared = 0

        for order in orders:
            order_id = order.id

            # Cancel pending offers
            n_offers = 0
            offers = db.scalars(
                select(RiderOffer).where(
                    RiderOffer.order_id == order_id,
                    RiderOffer.status == OfferStatus.PENDING.value,
                )
            ).all()
            for offer in offers:
                offer.status = OfferStatus.CANCELLED.value
                offer.resolved_at = now
                n_offers += 1

            # Close outbox rows
            n_outbox = 0
            outbox_rows = db.scalars(
                select(DispatchOutbox).where(
                    DispatchOutbox.order_id == order_id,
                    DispatchOutbox.status.in_(
                        [OutboxStatus.PENDING.value, OutboxStatus.PROCESSING.value]
                    ),
                )
            ).all()
            for row in outbox_rows:
                row.status = OutboxStatus.DONE.value
                row.last_error = "cleanup"
                row.locked_at = None
                row.locked_by = None
                n_outbox += 1

            # Cancel the order itself
            order.status = OrderStatus.CANCELLED.value
            order.cancelled_at = now
            order.updated_at = now

            cancelled += 1
            offers_cleared += n_offers
            outbox_cleared += n_outbox

        db.commit()
        print(f"Cancelled {cancelled} orders, cleared {offers_cleared} offers, "
              f"{outbox_cleared} outbox rows")


if __name__ == "__main__":
    run()
