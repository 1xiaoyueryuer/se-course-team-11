from fastapi import APIRouter

from consultation_service.api import staff_tickets, tickets

api_router = APIRouter()
api_router.include_router(tickets.router)
api_router.include_router(staff_tickets.router)
