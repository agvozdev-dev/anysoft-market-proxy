from fastapi import APIRouter

from app.api.v1 import auth, health

router = APIRouter(prefix="/v1")

router.include_router(health.router, tags=["health"])
router.include_router(auth.router, prefix="/auth", tags=["auth"])
