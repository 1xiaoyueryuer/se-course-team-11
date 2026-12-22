from datetime import datetime
from typing import Literal

from pydantic import BaseModel

TicketStatus = Literal["submitted", "processing", "replied", "closed"]
EventType = Literal["submit", "accept", "reply", "close"]
ActionType = Literal["accept", "reply", "close"]


class TicketUnitOut(BaseModel):
    id: int
    name: str


class StudentBriefOut(BaseModel):
    student_no: str
    display_name: str | None = None


class TicketCoreOut(BaseModel):
    id: int
    public_no: str
    unit: TicketUnitOut
    content: str
    contact_phone: str | None = None
    status: TicketStatus
    created_at: datetime
    updated_at: datetime


class TicketImageOut(BaseModel):
    id: int
    original_name: str
    mime: str
    byte_size: int
    created_at: datetime


class TicketEventOut(BaseModel):
    id: int
    event_type: EventType
    status_after: TicketStatus
    content: str | None = None
    actor_unit: TicketUnitOut
    created_at: datetime


class TicketDetailOut(BaseModel):
    ticket: TicketCoreOut
    student: StudentBriefOut | None
    images: list[TicketImageOut]
    events: list[TicketEventOut]


class TicketStaffDetailOut(TicketDetailOut):
    allowed_actions: list[ActionType]


class TicketListItemOut(BaseModel):
    id: int
    public_no: str
    unit: TicketUnitOut
    content_excerpt: str
    status: TicketStatus
    image_count: int
    created_at: datetime
    updated_at: datetime


class TicketListOut(BaseModel):
    items: list[TicketListItemOut]
    total: int
    page: int
    page_size: int


class TicketMineItemOut(BaseModel):
    id: int
    public_no: str
    unit: TicketUnitOut
    content_excerpt: str
    status: TicketStatus
    last_event_at: datetime
    created_at: datetime


class TicketMineListOut(BaseModel):
    items: list[TicketMineItemOut]
    total: int
    page: int
    page_size: int


class StaffTicketItemOut(BaseModel):
    id: int
    public_no: str
    student: StudentBriefOut
    contact_phone: str
    content_excerpt: str
    status: TicketStatus
    last_event_at: datetime
    created_at: datetime


class StaffTicketListOut(BaseModel):
    items: list[StaffTicketItemOut]
    total: int
    page: int
    page_size: int


class TicketEventIn(BaseModel):
    event_type: ActionType
    content: str | None = None


class TicketStatusOut(BaseModel):
    id: int
    status: TicketStatus
    updated_at: datetime


class TicketEventResultOut(BaseModel):
    ticket: TicketStatusOut
    event: TicketEventOut
    allowed_actions: list[ActionType]
