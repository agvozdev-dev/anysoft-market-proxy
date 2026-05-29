from fastapi import APIRouter

from app.api.v1 import auth, cart, catalog, checkout, health, orders, vendor, vendors

router = APIRouter(prefix="/v1")

router.include_router(health.router, tags=["health"])
router.include_router(auth.router, prefix="/auth", tags=["auth"])
router.include_router(catalog.router, prefix="/catalog", tags=["catalog"])
router.include_router(orders.router, prefix="/orders", tags=["orders"])
router.include_router(vendors.router, prefix="/vendors", tags=["vendors"])
router.include_router(vendor.router, prefix="/vendor", tags=["vendor"])
router.include_router(cart.router, prefix="/cart", tags=["cart"])
router.include_router(checkout.router, prefix="/checkout", tags=["checkout"])
