from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models import Unit
from app.schemas.unit import UnitListOut, UnitOut

router = APIRouter(prefix="/units", tags=["units"])


@router.get("", response_model=UnitListOut)
def list_units(
    unit_type: Literal["department", "college"] | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
) -> UnitListOut:
    stmt = select(Unit).where(Unit.is_active.is_(True))
    if unit_type is not None:
        stmt = stmt.where(Unit.unit_type == unit_type)
    stmt = stmt.order_by(Unit.sort_order.asc(), Unit.id.asc())
    units = db.scalars(stmt).all()
    return UnitListOut(items=[UnitOut.model_validate(unit) for unit in units])
