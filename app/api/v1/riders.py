import uuid
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import AuthenticatedUser, get_current_user, get_db, require_role
from app.core.exceptions import AppError
from app.models.user import UserRole
from app.schemas.rider import RiderLocationResponse, RiderLocationUpdateRequest
from app.services import dispatch_service, location_service, tracking_service

router = APIRouter(prefix="/riders", tags=["riders"])


@router.post("/{rider_id}/location", response_model=RiderLocationResponse)
def update_location(
    rider_id: int,
    body: RiderLocationUpdateRequest,
    current_user: AuthenticatedUser = Depends(require_role(UserRole.RIDER)),
    db: Session = Depends(get_db),
) -> RiderLocationResponse:
    if current_user.id != rider_id:
        raise AppError(403, "FORBIDDEN", "Riders may only update their own location")

    data = location_service.update_rider_location(
        rider_id=rider_id,
        lat=body.lat,
        lng=body.lng,
        timestamp=body.timestamp,
    )
    tracking_service.fanout_rider_location(
        db=db,
        rider_id=rider_id,
        lat=data["lat"],
        lng=data["lng"],
        timestamp=data["timestamp"],
    )
    return RiderLocationResponse(
        rider_id=data["rider_id"],
        lat=data["lat"],
        lng=data["lng"],
        timestamp=data["timestamp"],
        online=True,
    )


@router.get("/{rider_id}/location", response_model=RiderLocationResponse)
def get_location(
    rider_id: int,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> RiderLocationResponse:
    if current_user.role not in (UserRole.ADMIN.value, UserRole.RIDER.value):
        raise AppError(403, "FORBIDDEN", "Not allowed to view rider location")
    if current_user.role == UserRole.RIDER.value and current_user.id != rider_id:
        raise AppError(403, "FORBIDDEN", "Riders may only view their own location")

    data = location_service.get_location(rider_id=rider_id)
    if data is None or not data.get("online"):
        raise AppError(404, "RIDER_OFFLINE", "Rider location not available or rider is offline")
    return RiderLocationResponse(
        rider_id=data["rider_id"],
        lat=data["lat"],
        lng=data["lng"],
        timestamp=data["timestamp"],
        online=True,
    )


@router.get("/{rider_id}/offers")
def list_offers(
    rider_id: int,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    offers = dispatch_service.list_offers(db, rider_id, current_user)
    return {
        "offers": [
            {
                "offer_id": str(offer.id),
                "order_id": str(offer.order_id),
                "status": offer.status,
                "expires_at": offer.expires_at.isoformat(),
                "distance_km": offer.distance_km,
            }
            for offer in offers
        ]
    }


@router.post("/{rider_id}/offers/{offer_id}/accept")
def accept_offer(
    rider_id: int,
    offer_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    offer = dispatch_service.accept_offer(db, rider_id, offer_id, current_user)
    return {
        "offer_id": str(offer.id),
        "order_id": str(offer.order_id),
        "rider_id": offer.rider_id,
        "status": offer.status,
    }
