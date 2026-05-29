"""Checkout-роутер: /v1/checkout/* → WooCommerce Store API v1 + WC REST API v3.

Маршруты:
  GET  /checkout/shipping-methods  — агрегация зон доставки из WC REST v3 (кэш 5 мин)
  GET  /checkout/payment-methods   — список активных методов оплаты из Store API (кэш 5 мин)
  POST /checkout                   — оформление заказа (аутентифицированный пользователь)
  POST /checkout/guest             — оформление заказа без авторизации (гость)
"""

import asyncio
import logging
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from app.cache import checkout_cache
from app.dependencies.cart_session import CartToken
from app.dependencies.http_client import get_store_client, get_wc_read_client
from app.dependencies.jwt_user import CurrentUser
from app.exceptions import AppError
from app.schemas.checkout import CheckoutRequest
from app.utils.http import raise_for_upstream_error

logger = logging.getLogger(__name__)
router = APIRouter()

StoreClient = Annotated[httpx.AsyncClient, Depends(get_store_client)]
WcReadClient = Annotated[httpx.AsyncClient, Depends(get_wc_read_client)]

_STORE_BASE = "/wp-json/wc/store/v1"
_WC_BASE = "/wp-json/wc/v3"

_PAYMENT_GATEWAYS_PATH = f"{_STORE_BASE}/payment-gateways"
_SHIPPING_ZONES_PATH = f"{_WC_BASE}/shipping/zones"
_CHECKOUT_PATH = f"{_STORE_BASE}/checkout"

# ---------------------------------------------------------------------------
# Внутренние хелперы
# ---------------------------------------------------------------------------


async def _upstream_get(
    client: httpx.AsyncClient,
    path: str,
    params: dict[str, Any] | None = None,
) -> httpx.Response:
    """GET к upstream API; сетевые ошибки нормализуются в AppError 502."""
    try:
        return await client.get(path, params=params)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Upstream API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


async def _store_post(
    client: httpx.AsyncClient,
    path: str,
    cart_token: str,
    json_body: dict[str, Any],
    bearer_token: str | None = None,
) -> httpx.Response:
    """POST к Store API с Cart-Token; опционально пробрасывает JWT."""
    headers: dict[str, str] = {"Cart-Token": cart_token}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    try:
        return await client.post(path, headers=headers, json=json_body)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Store API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


async def _fetch_zone_methods(
    wc_client: httpx.AsyncClient,
    zone: dict[str, Any],
) -> dict[str, Any] | None:
    """Загружает методы одной зоны доставки; возвращает None, если зона пропускается."""
    zone_id = zone.get("id")
    if zone_id is None:
        logger.warning("Зона доставки без поля id: %s", zone)
        return None

    response = await _upstream_get(wc_client, f"{_SHIPPING_ZONES_PATH}/{zone_id}/methods")
    if not response.is_success:
        logger.warning("Не удалось получить методы для зоны %s: HTTP %s", zone_id, response.status_code)
        return None

    enabled_methods = [m for m in response.json() if m.get("enabled")]
    if not enabled_methods:
        return None

    return {
        "zone_id": zone_id,
        "zone_name": zone.get("name", ""),
        "order": zone.get("order", 0),
        "methods": [
            {
                "id": m.get("id"),
                "instance_id": m.get("instance_id"),
                "title": m.get("title"),
                "method_id": m.get("method_id"),
                "method_title": m.get("method_title"),
                "method_description": m.get("method_description", ""),
                "settings": m.get("settings", {}),
            }
            for m in enabled_methods
        ],
    }


async def _fetch_shipping_methods(wc_client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """Агрегирует зоны доставки и их методы из WC REST API v3.

    Запросы по методам всех зон выполняются параллельно через asyncio.gather.
    Зоны без включённых методов и зоны с ошибками пропускаются.
    """
    zones_resp = await _upstream_get(wc_client, _SHIPPING_ZONES_PATH)
    raise_for_upstream_error(zones_resp, resource="ShippingZones", logger=logger)

    zones: list[dict[str, Any]] = zones_resp.json()

    zone_results = await asyncio.gather(
        *[_fetch_zone_methods(wc_client, zone) for zone in zones],
        return_exceptions=True,
    )

    result: list[dict[str, Any]] = []
    for item in zone_results:
        if isinstance(item, BaseException):
            logger.error("Ошибка при загрузке методов зоны: %s", item)
            continue
        if item is not None:
            result.append(item)

    return result


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/shipping-methods")
async def get_shipping_methods(wc_client: WcReadClient) -> dict[str, Any]:
    """Список доступных зон и методов доставки.

    Агрегирует данные из WC REST API v3 (/shipping/zones + /shipping/zones/{id}/methods).
    Запросы по методам каждой зоны выполняются параллельно.
    Кэшируется на 5 минут — методы доставки меняются редко.
    """
    cached: list[dict[str, Any]] | None = checkout_cache.get("shipping_methods")
    if cached is not None:
        logger.debug("checkout cache hit: shipping_methods")
        return {"items": cached}

    logger.info("checkout cache miss: shipping_methods, fetching from WC API")
    zones_with_methods = await _fetch_shipping_methods(wc_client)
    checkout_cache.set("shipping_methods", zones_with_methods)
    return {"items": zones_with_methods}


@router.get("/payment-methods")
async def get_payment_methods(store_client: StoreClient) -> dict[str, Any]:
    """Список активных методов оплаты из WooCommerce Store API.

    Фильтрует только enabled=true. Кэшируется на 5 минут.
    """
    cached: list[dict[str, Any]] | None = checkout_cache.get("payment_methods")
    if cached is not None:
        logger.debug("checkout cache hit: payment_methods")
        return {"items": cached}

    logger.info("checkout cache miss: payment_methods, fetching from Store API")
    response = await _upstream_get(store_client, _PAYMENT_GATEWAYS_PATH)
    raise_for_upstream_error(response, resource="PaymentGateways", logger=logger)

    all_gateways: list[dict[str, Any]] = response.json()
    enabled = [gw for gw in all_gateways if gw.get("enabled")]
    checkout_cache.set("payment_methods", enabled)
    return {"items": enabled}


@router.post("", status_code=status.HTTP_201_CREATED)
async def checkout(
    body: CheckoutRequest,
    user: CurrentUser,
    store_client: StoreClient,
    cart_token: CartToken,
) -> dict[str, Any]:
    """Оформление заказа для авторизованного пользователя.

    JWT пробрасывается через user.raw_token — WooCommerce привязывает заказ
    к пользователю по переданному Bearer-токену.
    """
    logger.info("checkout: user=%s payment_method=%s", user.id, body.payment_method)
    payload = body.model_dump(exclude_unset=True)
    response = await _store_post(
        store_client,
        _CHECKOUT_PATH,
        cart_token,
        payload,
        bearer_token=user.raw_token,
    )
    raise_for_upstream_error(response, resource="Checkout", logger=logger)
    return response.json()


@router.post("/guest", status_code=status.HTTP_201_CREATED)
async def checkout_guest(
    body: CheckoutRequest,
    store_client: StoreClient,
    cart_token: CartToken,
) -> dict[str, Any]:
    """Оформление заказа без авторизации (гостевой чекаут).

    Поле email обязательно — WooCommerce требует его для создания гостевого заказа.
    JWT не передаётся; заказ остаётся анонимным.
    """
    if not body.email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="email is required for guest checkout",
        )
    logger.info("guest checkout: payment_method=%s", body.payment_method)
    payload = body.model_dump(exclude_unset=True)
    response = await _store_post(store_client, _CHECKOUT_PATH, cart_token, payload)
    raise_for_upstream_error(response, resource="GuestCheckout", logger=logger)
    return response.json()
