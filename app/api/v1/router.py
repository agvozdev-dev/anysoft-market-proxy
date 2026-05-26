from fastapi import APIRouter

from app.api.v1 import auth, catalog, health, orders

router = APIRouter(prefix="/v1")

router.include_router(health.router, tags=["health"])
router.include_router(auth.router, prefix="/auth", tags=["auth"])
router.include_router(catalog.router, prefix="/catalog", tags=["catalog"])
router.include_router(orders.router, prefix="/orders", tags=["orders"])
