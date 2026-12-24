"""智能问答服务的请求与响应契约（简易检索版）。"""

from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=500, description="学生的自然语言问题")


class CitationOut(BaseModel):
    consultation_id: int
    question: str
    answer: str
    unit_name: str | None
    topic_name: str | None
    closed_at: str | None


class ChatResponse(BaseModel):
    mode: str
    ai_generated: bool
    answer: str
    citations: list[CitationOut]
    notice: str
