"""智能问答服务的请求／响应契约。

对外只用 ``/api/v1``；列表统一 ``items/page/page_size/total``；
chat 支持 JSON 与 SSE 两种返回（见 router_chat）。
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# 提问长度上限由环境变量决定，这里只做兜底校验。
Question = Annotated[str, Field(min_length=1, max_length=2000, description="用户提问文本")]


class ChatRequest(BaseModel):
    question: Question
    conversation_id: int | None = Field(
        default=None, description="续接已有会话时传会话 ID；不传则新建会话"
    )
    stream: bool = Field(
        default=False, description="是否要求 SSE 流式返回（也可由 Accept 头决定）"
    )


class CitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rank: int
    consultation_id: str
    unit_name: str
    published_at: datetime | None = None
    source_url: str
    snippet: str
    referenced: bool


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int
    role: Literal["user", "assistant"]
    content: str
    generation_status: Literal["completed", "stopped", "failed"]
    has_basis: bool | None = None
    error_message: str | None = None
    model: str | None = None
    latency_ms: int | None = None
    created_at: datetime
    citations: list[CitationOut] = []


class ChatResponse(BaseModel):
    conversation_id: int
    message: ChatMessageOut
    answered: bool = Field(description="是否依据公开答复回答了问题")
    transfer_hint: bool = Field(
        default=False, description="是否需要引导转人工（无依据时置真）"
    )


class ConversationCreateRequest(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=120)] | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[ChatMessageOut] = []


class FeedbackRequest(BaseModel):
    rating: Literal["up", "down"]


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    message_id: int
    rating: Literal["up", "down"]


class MessageFeedbackOut(BaseModel):
    message_id: int
    rating: Literal["up", "down"] | None = None


# ── 来源浏览视图（导入语料只读浏览）──


class ImportedEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    status_text: str
    status_code: str
    occurred_at: datetime | None = None
    unit_label: str
    unit_name: str
    content_label: str
    content: str | None = None
    image_count: int = 0


class ImportedConsultationListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    consultation_id: str
    unit_name: str
    status: str
    question: str
    asked_at: datetime | None = None
    answered_at: datetime | None = None
    event_count: int
    image_count: int
    source_url: str


class ImportedConsultationDetailOut(ImportedConsultationListItem):
    answer: str | None = None
    events: list[ImportedEventOut] = []


class PublicationChangedRequest(BaseModel):
    """内部接口：公开版本变更／失效事件（幂等）。"""

    event_id: Annotated[str, Field(min_length=1, max_length=64)]
    action: Literal["upsert", "invalidate"]
    consultation_id: Annotated[str, Field(min_length=1, max_length=64)]
    doc_type: Literal["question", "reply", "corrected_reply"] | None = None
    version: int = Field(default=1, ge=1)
    unit_name: str = ""
    question_text: str = ""
    reply_text: str = ""
    published_at: datetime | None = None
    source_url: str = ""
