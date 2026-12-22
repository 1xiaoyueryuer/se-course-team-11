from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from consultation_service.api.deps import get_directory, require_staff
from consultation_service.db import get_db
from consultation_service.principal import Principal
from consultation_service.schemas import (
    StaffTicketListOut,
    TicketEventIn,
    TicketEventResultOut,
    TicketStaffDetailOut,
    TicketStatus,
)
from consultation_service import ticket_service
from se_course_common.identity_client import IdentityDirectory

router = APIRouter(prefix="/staff/tickets", tags=["staff-tickets"])


@router.get("", response_model=StaffTicketListOut)
def list_staff_tickets(
    unit_id: int | None = Query(default=None, ge=1),
    ticket_status: TicketStatus | None = Query(default=None, alias="status"),
    keyword: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    sort: Literal["latest", "oldest"] = Query(default="latest"),
    current_user: Principal = Depends(require_staff),
    directory: IdentityDirectory = Depends(get_directory),
    db: Session = Depends(get_db),
) -> StaffTicketListOut:
    return ticket_service.list_staff_tickets(
        db,
        directory,
        current_user,
        unit_id=unit_id,
        status=ticket_status,
        keyword=keyword,
        page=page,
        page_size=page_size,
        sort=sort,
    )


@router.get("/{ticket_id}", response_model=TicketStaffDetailOut)
def get_staff_ticket(
    ticket_id: int,
    current_user: Principal = Depends(require_staff),
    directory: IdentityDirectory = Depends(get_directory),
    db: Session = Depends(get_db),
) -> TicketStaffDetailOut:
    return ticket_service.get_staff_ticket_detail(db, directory, current_user, ticket_id)


@router.post("/{ticket_id}/events", response_model=TicketEventResultOut)
def create_ticket_event(
    ticket_id: int,
    payload: TicketEventIn,
    current_user: Principal = Depends(require_staff),
    directory: IdentityDirectory = Depends(get_directory),
    db: Session = Depends(get_db),
) -> TicketEventResultOut:
    return ticket_service.apply_staff_event(
        db,
        directory,
        current_user,
        ticket_id,
        payload.event_type,
        payload.content,
    )
