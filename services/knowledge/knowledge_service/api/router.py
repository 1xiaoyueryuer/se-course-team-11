from fastapi import APIRouter

from knowledge_service.api import qa

api_router = APIRouter()
api_router.include_router(qa.router)
