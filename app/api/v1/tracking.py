from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from app.core.dependencies import AuthenticatedUser, get_current_user, get_db
from app.services import order_service, tracking_service

router = APIRouter(prefix="/orders", tags=["tracking"])


@router.get("/{order_id}/track")
def track_order(
    order_id: int,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    order_service.get_order(db, order_id, current_user)
    bind = db.get_bind()
    maker = sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)
    parsed_id = None
    if last_event_id:
        try:
            parsed_id = int(last_event_id)
        except ValueError:
            parsed_id = None
    stream = tracking_service.iter_order_events(maker, order_id, parsed_id)
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
