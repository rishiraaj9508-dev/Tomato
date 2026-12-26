"""Straight-line ETA.

Distance is haversine (great circle), divided by ETA_SPEED_KMH.
This is not a road route, does not include traffic, and must not be
presented as a precise travel time.
"""

from app.core.config import get_settings
from app.models.operations import RestaurantProfile
from app.models.order import Order, OrderStatus
from app.utils.geo import haversine_km


def _seconds(distance_km: float, speed_kmh: float) -> int:
    return max(0, int(round((distance_km / speed_kmh) * 3600)))


def estimate_eta_seconds(
    order: Order,
    rider_point: tuple[float, float] | None,
    restaurant: RestaurantProfile | None,
) -> int | None:
    if order.status == OrderStatus.DELIVERED.value:
        return 0
    if order.status == OrderStatus.CANCELLED.value:
        return None
    if rider_point is None or order.delivery_lat is None or order.delivery_lng is None:
        return None

    speed = get_settings().ETA_SPEED_KMH
    if speed <= 0:
        return None

    rider_lat, rider_lng = rider_point
    to_customer = haversine_km(rider_lat, rider_lng, order.delivery_lat, order.delivery_lng)
    if order.status == OrderStatus.PICKED_UP.value:
        return _seconds(to_customer, speed)

    if restaurant is not None and order.status in {
        OrderStatus.PLACED.value,
        OrderStatus.ACCEPTED.value,
        OrderStatus.READY.value,
    }:
        to_restaurant = haversine_km(rider_lat, rider_lng, restaurant.lat, restaurant.lng)
        restaurant_to_customer = haversine_km(
            restaurant.lat, restaurant.lng, order.delivery_lat, order.delivery_lng
        )
        return _seconds(to_restaurant + restaurant_to_customer, speed)
    return _seconds(to_customer, speed)
