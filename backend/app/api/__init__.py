from fastapi import APIRouter

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.files import router as file_router
from app.api.studies import router as studies_router
from app.api.user import router as user_router

api = APIRouter(prefix="/api")
api.include_router(auth_router)
api.include_router(user_router)
api.include_router(file_router)
api.include_router(studies_router)
api.include_router(admin_router)
