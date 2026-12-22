from fastapi import APIRouter

from identity_service.api import auth, units

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(units.router)
