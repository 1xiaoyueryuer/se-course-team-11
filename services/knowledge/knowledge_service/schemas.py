from datetime import datetime
from typing import Literal

from pydantic import BaseModel

QaStatus = Literal["submitted", "replied", "closed"]
EventStatusCode = Literal["submitted", "replied", "closed", "followup"]


class QaListItemOut(BaseModel):
    id: int
    consultation_id: str
    unit_name: str
    question_excerpt: str
    answer_excerpt: str | None = None
    status: QaStatus
    asked_at: datetime | None = None
    answered_at: datetime | None = None
    event_count: int
    image_count: int
    collected_at: datetime


class QaListOut(BaseModel):
    items: list[QaListItemOut]
    total: int
    page: int
    page_size: int


class QaImageOut(BaseModel):
    id: int
    original_name: str
    mime: str
    byte_size: int


class QaEventOut(BaseModel):
    id: int
    seq: int
    status_code: EventStatusCode
    status_text: str
    occurred_at: datetime | None = None
    unit_label: str
    unit_name: str
    content_label: str
    content: str | None = None
    images: list[QaImageOut]


class QaCoreOut(BaseModel):
    id: int
    consultation_id: str
    unit_name: str
    question: str
    answer: str | None = None
    status: QaStatus
    asked_at: datetime | None = None
    answered_at: datetime | None = None
    source_url: str
    collected_at: datetime
    event_count: int
    image_count: int


class QaDetailOut(BaseModel):
    qa: QaCoreOut
    events: list[QaEventOut]


class StatusCountsOut(BaseModel):
    submitted: int = 0
    replied: int = 0
    closed: int = 0


class UnitCountOut(BaseModel):
    unit_name: str
    count: int


class QaStatsOut(BaseModel):
    total: int
    unit_count: int
    image_count: int
    status_counts: StatusCountsOut
    earliest_asked_at: datetime | None = None
    latest_asked_at: datetime | None = None
    units: list[UnitCountOut]
