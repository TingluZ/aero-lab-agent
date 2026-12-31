from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.common.response import Response
from app.database import get_db
from app.dependencies.auth import get_current_admin
from app.models.user import User
from app.services import cost_service

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/costs")
def costs(
    month: str | None = None,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Estimated spend for a month (default: this one) by kind, day and user, against
    MONTHLY_BUDGET_USD. Guests are one row."""
    return Response.success(data=cost_service.report(db, month))
