from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from consultation_service.api.deps import get_current_user, get_directory, require_student
from consultation_service.db import get_db
from consultation_service.principal import Principal
from consultation_service.schemas import (
    TicketDetailOut,
    TicketListOut,
    TicketMineListOut,
    TicketStatus,
)
from consultation_service import ticket_service
from se_course_common.identity_client import IdentityDirectory

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.post("", response_model=TicketDetailOut, status_code=status.HTTP_201_CREATED)
def create_ticket(
    unit_id: int = Form(...),
    content: str = Form(...),
    contact_phone: str | None = Form(default=None),
    images: list[UploadFile] | None = File(default=None),
    current_user: Principal = Depends(require_student),
    directory: IdentityDirectory = Depends(get_directory),
    db: Session = Depends(get_db),
) -> TicketDetailOut:
    return ticket_service.create_ticket(
        db,
        directory,
        current_user,
        unit_id=unit_id,
        content=content,
        contact_phone=contact_phone,
        uploads=images,
    )


@router.get("", response_model=TicketListOut)
def list_tickets(
    unit_id: int | None = Query(default=None, ge=1),
    ticket_status: TicketStatus | None = Query(default=None, alias="status"),
    keyword: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    sort: Literal["latest", "oldest"] = Query(default="latest"),
    current_user: Principal = Depends(get_current_user),
    directory: IdentityDirectory = Depends(get_directory),
    db: Session = Depends(get_db),
) -> TicketListOut:
    return ticket_service.list_public_tickets(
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


@router.get("/mine", response_model=TicketMineListOut)
def list_my_tickets(
    ticket_status: TicketStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    current_user: Principal = Depends(require_student),
    directory: IdentityDirectory = Depends(get_directory),
    db: Session = Depends(get_db),
) -> TicketMineListOut:
    return ticket_service.list_my_tickets(
        db,
        directory,
        current_user,
        status=ticket_status,
        page=page,
        page_size=page_size,
    )


@router.get("/{ticket_id}", response_model=TicketDetailOut)
def get_ticket(
    ticket_id: int,
    current_user: Principal = Depends(get_current_user),
    directory: IdentityDirectory = Depends(get_directory),
    db: Session = Depends(get_db),
) -> TicketDetailOut:
    return ticket_service.get_ticket_detail(db, directory, current_user, ticket_id)


@router.get("/{ticket_id}/images/{image_id}")
def get_ticket_image(
    ticket_id: int,
    image_id: int,
    current_user: Principal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    image, path = ticket_service.get_ticket_image(db, current_user, ticket_id, image_id)
    return FileResponse(
        path,
        media_type=image.mime,
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
