from fastapi import APIRouter

from app.api.v1.router import api_router as v1_router

api_router = APIRouter()
# We mount the v1 router. In app/main.py, we prefix the entire api_router with /api/v1.
api_router.include_router(v1_router)
