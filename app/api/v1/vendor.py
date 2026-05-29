"""Vendor-роутер: /v1/vendor/* → Dokan REST API v1.

Все маршруты требуют аутентификации. Входящий JWT проксируется в Dokan
без повторной верификации на стороне WordPress — Simple JWT Login + Dokan Pro
аутентифицируют пользователя по переданному Bearer-токену самостоятельно.
"""

import logging
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Query, Security
from fastapi.security import HTTPAuthorizationCredentials

from app.dependencies.http_client import get_http_client
from app.dependencies.jwt_user import CurrentUser, bearer_scheme
from app.utils.dokan import dokan_get
from app.utils.http import paginated_raw, raise_for_upstream_error

logger = logging.getLogger(__name__)
router = APIRouter()

HttpClient = Annotated[httpx.AsyncClient, Depends(get_http_client)]

_DOKAN_BASE = "/wp-json/dokan/v1"


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/dashboard")
async def get_vendor_dashboard(
    user: CurrentUser,
    creds: Annotated[HTTPAuthorizationCredentials, Security(bearer_scheme)],
    client: HttpClient,
) -> dict[str, Any]:
    """Сводка дашборда текущего продавца из Dokan API.

    Возвращает статистику продаж, балансы и другие метрики продавца.
    Данные специфичны для аутентифицированного пользователя — не кэшируются.
    """
    logger.info("vendor=%s requesting dashboard", user.id)
    response = await dokan_get(client, f"{_DOKAN_BASE}/dashboard", token=creds.credentials)
    raise_for_upstream_error(response, resource="VendorDashboard", logger=logger)
    return response.json()


@router.get("/products")
async def list_vendor_products(
    user: CurrentUser,
    creds: Annotated[HTTPAuthorizationCredentials, Security(bearer_scheme)],
    client: HttpClient,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """Список товаров текущего продавца из Dokan API.

    Возвращает только товары, принадлежащие аутентифицированному продавцу.
    Не кэшируется — данные могут меняться после каждой операции с товарами.
    """
    logger.info("vendor=%s listing own products page=%s per_page=%s", user.id, page, per_page)
    response = await dokan_get(
        client,
        f"{_DOKAN_BASE}/products",
        token=creds.credentials,
        params={"page": page, "per_page": per_page},
    )
    raise_for_upstream_error(response, resource="VendorProducts", logger=logger)
    return paginated_raw(response)
