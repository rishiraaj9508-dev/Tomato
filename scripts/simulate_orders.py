"""Dispatch benchmark simulator: 100 riders & 200-300 orders."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import time
import uuid

from sqlalchemy import func, select

from app.core.config import configure_logging, get_settings
from app.core.dependencies import AuthenticatedUser
from app.database.session import get_session_factory
from app.models.operations import OfferStatus, RiderOffer, RiderProfile
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.user import UserRole
from app.schemas.order import OrderCreateRequest, OrderItemSchema
from app.services import auth_service, dispatch_service, location_service, order_service


def run_simulation(num_riders: int = 100, num_orders: int = 250, rider_capacity: int = 3) -> dict:
    settings = get_settings()
    configure_logging("WARNING")
    factory = get_session_factory()

    base_lat, base_lng = settings.CITY_LAT, settings.CITY_LNG
    rider_ids: list[int] = []
    restaurant_ids: list[int] = []
    customer_ids: list[int] = []

    with factory() as db:
        for i in range(num_riders):
            u = auth_service.register_user(
                db, f"sim-rider-{uuid.uuid4().hex[:10]}@example.com", "SimPass123!", UserRole.RIDER.value
            )
            prof = db.get(RiderProfile, u.id)
            if prof:
                prof.capacity = rider_capacity
                prof.is_available = True
                db.commit()
            location_service.update_rider_location(
                u.id, base_lat + (i % 10) * 0.002, base_lng + (i // 10) * 0.002
            )
            rider_ids.append(u.id)

        for _ in range(5):
            u = auth_service.register_user(
                db, f"sim-rest-{uuid.uuid4().hex[:10]}@example.com", "SimPass123!", UserRole.RESTAURANT.value
            )
            restaurant_ids.append(u.id)

        for _ in range(20):
            u = auth_service.register_user(
                db, f"sim-cust-{uuid.uuid4().hex[:10]}@example.com", "SimPass123!", UserRole.CUSTOMER.value
            )
            customer_ids.append(u.id)

    order_ids: list[int] = []
    start = time.perf_counter()

    with factory() as db:
        for i in range(num_orders):
            cust_id = customer_ids[i % len(customer_ids)]
            rest_id = restaurant_ids[i % len(restaurant_ids)]
            order, _ = order_service.create_order(
                db,
                customer_id=cust_id,
                payload=OrderCreateRequest(
                    restaurant_id=rest_id,
                    items=[OrderItemSchema(name="Sim Meal", qty=1, unit_price="150.00")],
                ),
                idempotency_key=f"sim-{uuid.uuid4().hex}",
            )
            order.payment_status = PaymentStatus.PAID.value
            db.commit()
            rest_actor = AuthenticatedUser(id=rest_id, role=UserRole.RESTAURANT.value)
            order_service.transition_order_status(db, order.id, OrderStatus.ACCEPTED, rest_actor)
            order_service.transition_order_status(db, order.id, OrderStatus.READY, rest_actor)
            order_ids.append(order.id)

    def dispatch_and_accept_loop() -> None:
        for _ in range(5):
            with factory() as db:
                dispatch_service.process_available(db, worker_id="sim-worker")
            with factory() as db:
                pending = db.scalars(
                    select(RiderOffer).where(
                        RiderOffer.order_id.in_(order_ids),
                        RiderOffer.status == OfferStatus.PENDING.value,
                    )
                ).all()
                for offer in pending:
                    try:
                        dispatch_service.accept_offer(
                            db,
                            offer.rider_id,
                            offer.id,
                            AuthenticatedUser(id=offer.rider_id, role=UserRole.RIDER.value),
                        )
                    except Exception:
                        pass

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: dispatch_and_accept_loop(), range(4)))

    elapsed = time.perf_counter() - start

    with factory() as db:
        assigned = db.scalar(
            select(func.count()).select_from(Order).where(
                Order.id.in_(order_ids), Order.rider_id.is_not(None)
            )
        )
        dup_offers = db.execute(
            select(RiderOffer.order_id, func.count())
            .where(RiderOffer.order_id.in_(order_ids), RiderOffer.status == OfferStatus.ACCEPTED.value)
            .group_by(RiderOffer.order_id)
            .having(func.count() > 1)
        ).all()
        over_cap = db.execute(
            select(Order.rider_id, func.count())
            .where(Order.id.in_(order_ids), Order.rider_id.is_not(None))
            .group_by(Order.rider_id)
            .having(func.count() > rider_capacity)
        ).all()

    return {
        "riders": num_riders,
        "orders": num_orders,
        "assigned": int(assigned or 0),
        "elapsed_seconds": round(elapsed, 2),
        "duplicate_assignments": len(dup_offers),
        "capacity_violations": len(over_cap),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--riders", type=int, default=100)
    parser.add_argument("--orders", type=int, default=250)
    parser.add_argument("--capacity", type=int, default=3)
    args = parser.parse_args()
    print(run_simulation(args.riders, args.orders, args.capacity))
