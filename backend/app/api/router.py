from fastapi import APIRouter

from app.api.routes.ai import router as ai_router
from app.api.routes.audit_logs import router as audit_logs_router
from app.api.routes.auth import router as auth_router
from app.api.routes.conversations import router as conversations_router
from app.api.routes.database_connections import router as database_connections_router
from app.api.routes.metadata import router as metadata_router
from app.api.routes.permissions import router as permissions_router
from app.api.routes.roles import router as roles_router
from app.api.routes.execution import router as execution_router
from app.api.routes.users import router as users_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(roles_router)
api_router.include_router(permissions_router)
api_router.include_router(database_connections_router)
api_router.include_router(metadata_router)
api_router.include_router(ai_router)
api_router.include_router(conversations_router)
api_router.include_router(execution_router)
api_router.include_router(audit_logs_router)
