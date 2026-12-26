from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.dependencies import AuthenticatedUser, get_db, require_role
from app.models.user import UserRole
from app.services import support_service

router = APIRouter(prefix="/support", tags=["support"])


class SupportAskRequest(BaseModel):
    order_id: int = Field(gt=0)
    question: str = Field(min_length=1, max_length=500)


@router.post("/ask")
def ask_support(
    body: SupportAskRequest,
    current_user: AuthenticatedUser = Depends(require_role(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> dict:
    return support_service.ask(
        db=db,
        actor=current_user,
        order_id=body.order_id,
        question=body.question,
    )
