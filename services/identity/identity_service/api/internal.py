from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from identity_service.config import get_settings
from identity_service.db import get_db
from identity_service.models import Unit, User
from identity_service.schemas import (
    BatchIdsIn,
    UnitBatchOut,
    UnitRefOut,
    UserBatchOut,
    UserRefOut,
)
from se_course_common.web import make_internal_token_dependency

require_internal_token = make_internal_token_dependency(get_settings().internal_token)

router = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)


@router.post("/users:batch", response_model=UserBatchOut)
def batch_users(
    payload: BatchIdsIn,
    db: Session = Depends(get_db),
    _: None = Depends(require_internal_token),
) -> UserBatchOut:
    rows = db.scalars(select(User).where(User.id.in_(payload.ids))).all()
    return UserBatchOut(items=[UserRefOut.model_validate(row) for row in rows])


@router.post("/units:batch", response_model=UnitBatchOut)
def batch_units(
    payload: BatchIdsIn,
    db: Session = Depends(get_db),
    _: None = Depends(require_internal_token),
) -> UnitBatchOut:
    rows = db.scalars(select(Unit).where(Unit.id.in_(payload.ids))).all()
    return UnitBatchOut(items=[UnitRefOut.model_validate(row) for row in rows])
