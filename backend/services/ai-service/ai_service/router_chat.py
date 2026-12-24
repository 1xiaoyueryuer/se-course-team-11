"""简易智能问答对外接口（经网关 `/api/v1/ai`）。"""

from fastapi import APIRouter

from ai_service import service
from ai_service.deps import StudentDep, consultation_client
from ai_service.schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


@router.post("/chat", response_model=ChatResponse, summary="简易智能问答")
def chat(payload: ChatRequest, _: StudentDep) -> dict:
    return service.answer_question(consultation_client(), payload.question)
