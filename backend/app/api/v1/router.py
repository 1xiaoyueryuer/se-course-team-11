from fastapi import APIRouter

from app.api.v1 import auth, staff_tickets, tickets, units

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(units.router)
api_router.include_router(tickets.router)
api_router.include_router(staff_tickets.router)
