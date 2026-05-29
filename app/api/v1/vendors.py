"""Vendors-роутер: /v1/vendors/* → Dokan REST API v1 (публичные маршруты)."""

import hashlib
import json
import logging
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Query, Request, status

from app.cache import vendors_cache
from app.dependencies.http_client import get_http_client, get_wc_write_client
from app.exceptions import AppError
from app.schemas.vendors import VendorRegisterRequest
from app.utils.http import paginated_raw, raise_for_upstream_error

logger = logging.getLogger(__name__)
router = APIRouter()

HttpClient = Annotated[httpx.AsyncClient, Depends(get_http_client)]
WcWriteClient = Annotated[httpx.AsyncClient, Depends(get_wc_write_client)]

_DOKAN_BASE = "/wp-json/dokan/v1"
_DOKAN_STORES = f"{_DOKAN_BASE}/stores"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _dokan_get(
    client: httpx.AsyncClient,
    path: str,
    params: dict[str, Any] | None = None,
) -> httpx.Response:
    """GET к Dokan API без авторизации. Сетевые ошибки → 502 UPSTREAM_ERROR."""
    try:
        return await client.get(path, params=params)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Dokan API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


async def _dokan_post(
    client: httpx.AsyncClient,
    path: str,
    json_body: dict[str, Any],
) -> httpx.Response:
    """POST к Dokan API. Сетевые ошибки → 502 UPSTREAM_ERROR."""
    try:
        return await client.post(path, json=json_body)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Dokan API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


def _cache_key(prefix: str, params: dict[str, Any]) -> str:
    """Строит детерминированный ключ кэша из префикса и словаря параметров."""
    return f"{prefix}:" + hashlib.md5(
        json.dumps(sorted(params.items())).encode()
    ).hexdigest()


# ---------------------------------------------------------------------------
# Static routes (declared before parametric to preserve routing conventions)
# ---------------------------------------------------------------------------


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_vendor(
    body: VendorRegisterRequest,
    client: WcWriteClient,
) -> dict[str, Any]:
    """Регистрация нового продавца через Dokan REST API.

    Использует WC write-ключи (Basic Auth), т.к. Dokan требует admin-авторизации.
    Поля, не переданные клиентом, не включаются в запрос (exclude_unset).
    """
    logger.info("vendor register: username=%s email=%s", body.username, body.email)
    response = await _dokan_post(client, f"{_DOKAN_STORES}/", body.model_dump(exclude_unset=True))
    raise_for_upstream_error(response, resource="VendorRegister", logger=logger)
    return response.json()


# ---------------------------------------------------------------------------
# Parametric routes
# ---------------------------------------------------------------------------


@router.get("/")
async def list_vendors(
    client: HttpClient,
    request: Request,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """Список публичных магазинов продавцов. Ответ кэшируется на 5 мин.

    Все query-параметры, кроме page и per_page, проксируются в Dokan напрямую
    (featured, search и т.д.). При добавлении нового явного Query-параметра
    его нужно также добавить в exclude-сет ниже.
    """
    extra = {k: v for k, v in request.query_params.items() if k not in {"page", "per_page"}}
    params: dict[str, Any] = {"page": page, "per_page": per_page, **extra}

    key = _cache_key("vendors", params)
    hit = vendors_cache.get(key)
    if hit is not None:
        logger.debug("vendors cache hit: %s", key)
        return hit

    response = await _dokan_get(client, _DOKAN_STORES, params)
    raise_for_upstream_error(response, resource="Vendors", logger=logger)
    result = paginated_raw(response)
    vendors_cache.set(key, result)
    return result


@router.get("/{vendor_id}/products")
async def list_vendor_products(
    vendor_id: int,
    client: HttpClient,
    request: Request,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """Товары конкретного продавца (публичные). Ответ кэшируется на 5 мин.

    Все query-параметры, кроме page и per_page, проксируются в Dokan напрямую.
    При добавлении нового явного Query-параметра добавить его в exclude-сет ниже.
    """
    extra = {k: v for k, v in request.query_params.items() if k not in {"page", "per_page"}}
    params: dict[str, Any] = {"page": page, "per_page": per_page, **extra}

    key = _cache_key(f"vendor:{vendor_id}:products", params)
    hit = vendors_cache.get(key)
    if hit is not None:
        logger.debug("vendor products cache hit: %s", key)
        return hit

    response = await _dokan_get(client, f"{_DOKAN_STORES}/{vendor_id}/products", params)
    raise_for_upstream_error(response, resource="VendorProducts", logger=logger)
    result = paginated_raw(response)
    vendors_cache.set(key, result)
    return result


@router.get("/{vendor_id}/reviews")
async def list_vendor_reviews(
    vendor_id: int,
    client: HttpClient,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """Отзывы о продавце. Результат не кэшируется — данные меняются часто."""
    params: dict[str, Any] = {"page": page, "per_page": per_page}
    response = await _dokan_get(client, f"{_DOKAN_STORES}/{vendor_id}/reviews", params)
    raise_for_upstream_error(response, resource="VendorReviews", logger=logger)
    return paginated_raw(response)


@router.get("/{vendor_id}")
async def get_vendor(
    vendor_id: int,
    client: HttpClient,
) -> dict[str, Any]:
    """Детальная информация о магазине продавца. Ответ кэшируется на 5 мин."""
    key = f"vendor:{vendor_id}"
    hit = vendors_cache.get(key)
    if hit is not None:
        logger.debug("vendor cache hit: %s", key)
        return hit

    response = await _dokan_get(client, f"{_DOKAN_STORES}/{vendor_id}")
    raise_for_upstream_error(response, resource="Vendor", logger=logger)
    result: dict[str, Any] = response.json()
    vendors_cache.set(key, result)
    return result
