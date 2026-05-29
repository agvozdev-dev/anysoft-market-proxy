"""Cart-роутер: /v1/cart/* → WooCommerce Store API v1.

Все маршруты требуют заголовка X-Cart-Session (UUID), по которому зависимость
get_cart_token резолвит или создаёт Cart-Token на стороне WC Store API.
Cart-Token пробрасывается в каждый исходящий запрос к Store API.
"""

import logging
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Query, status

from app.dependencies.cart_session import CartToken
from app.dependencies.http_client import get_store_client
from app.exceptions import AppError
from app.schemas.cart import AddItemRequest, ApplyCouponRequest, UpdateItemRequest
from app.utils.http import raise_for_upstream_error

logger = logging.getLogger(__name__)
router = APIRouter()

StoreClient = Annotated[httpx.AsyncClient, Depends(get_store_client)]

_STORE_BASE = "/wp-json/wc/store/v1"
_CART = f"{_STORE_BASE}/cart"


# ---------------------------------------------------------------------------
# Внутренние хелперы для Store API с Cart-Token
# ---------------------------------------------------------------------------


def _cart_headers(cart_token: str) -> dict[str, str]:
    """Формирует заголовки с Cart-Token для Store API."""
    return {"Cart-Token": cart_token}


async def _store_get(
    client: httpx.AsyncClient,
    path: str,
    cart_token: str,
    params: dict[str, Any] | None = None,
) -> httpx.Response:
    try:
        return await client.get(path, headers=_cart_headers(cart_token), params=params)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Store API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


async def _store_post(
    client: httpx.AsyncClient,
    path: str,
    cart_token: str,
    json_body: dict[str, Any],
) -> httpx.Response:
    try:
        return await client.post(path, headers=_cart_headers(cart_token), json=json_body)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Store API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


async def _store_delete(
    client: httpx.AsyncClient,
    path: str,
    cart_token: str,
    params: dict[str, Any] | None = None,
) -> httpx.Response:
    try:
        return await client.delete(path, headers=_cart_headers(cart_token), params=params)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Store API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("")
async def get_cart(
    client: StoreClient,
    cart_token: CartToken,
) -> dict[str, Any]:
    """Текущее состояние корзины.

    X-Cart-Session → Cart-Token резолвится зависимостью get_cart_token;
    если Cart-Token ещё не создан, зависимость обращается к Store API
    и кэширует результат на 7 дней.
    """
    response = await _store_get(client, _CART, cart_token)
    raise_for_upstream_error(response, resource="Cart", logger=logger)
    return response.json()


@router.post("/items", status_code=status.HTTP_201_CREATED)
async def add_cart_item(
    body: AddItemRequest,
    client: StoreClient,
    cart_token: CartToken,
) -> dict[str, Any]:
    """Добавление товара в корзину."""
    logger.info("cart add item: product_id=%s qty=%s", body.id, body.quantity)
    payload: dict[str, Any] = {"id": body.id, "quantity": body.quantity}
    if body.variation_id is not None:
        payload["variation_id"] = body.variation_id
    if body.item_data:
        payload["item_data"] = body.item_data

    response = await _store_post(client, f"{_CART}/add-item", cart_token, payload)
    raise_for_upstream_error(response, resource="CartItem", logger=logger)
    return response.json()


@router.put("/items/{item_key}")
async def update_cart_item(
    item_key: str,
    body: UpdateItemRequest,
    client: StoreClient,
    cart_token: CartToken,
) -> dict[str, Any]:
    """Изменение количества товара в корзине по ключу позиции.

    Мобильный контракт — PUT; WC Store API принимает POST для всех мутаций корзины.
    """
    logger.info("cart update item: key=%s qty=%s", item_key, body.quantity)
    payload: dict[str, Any] = {"key": item_key, "quantity": body.quantity}
    response = await _store_post(client, f"{_CART}/update-item", cart_token, payload)
    raise_for_upstream_error(response, resource="CartItem", logger=logger)
    return response.json()


@router.delete("/items/{item_key}", status_code=status.HTTP_200_OK)
async def remove_cart_item(
    item_key: str,
    client: StoreClient,
    cart_token: CartToken,
) -> dict[str, Any]:
    """Удаление позиции из корзины по ключу.

    WC Store API принимает ключ позиции через query-параметр.
    """
    logger.info("cart remove item: key=%s", item_key)
    response = await _store_delete(
        client, f"{_CART}/remove-item", cart_token, params={"key": item_key}
    )
    raise_for_upstream_error(response, resource="CartItem", logger=logger)
    return response.json()


@router.post("/coupon")
async def apply_coupon(
    body: ApplyCouponRequest,
    client: StoreClient,
    cart_token: CartToken,
) -> dict[str, Any]:
    """Применение купона к корзине."""
    logger.info("cart apply coupon: code=%s", body.code)
    response = await _store_post(
        client, f"{_CART}/apply-coupon", cart_token, {"code": body.code}
    )
    raise_for_upstream_error(response, resource="Coupon", logger=logger)
    return response.json()


@router.delete("/coupon", status_code=status.HTTP_200_OK)
async def remove_coupon(
    client: StoreClient,
    cart_token: CartToken,
    code: str = Query(min_length=1),
) -> dict[str, Any]:
    """Удаление купона из корзины.

    Код купона передаётся как query-параметр: ?code=...
    """
    code = code.strip()
    logger.info("cart remove coupon: code=%s", code)
    response = await _store_delete(
        client, f"{_CART}/remove-coupon", cart_token, params={"code": code}
    )
    raise_for_upstream_error(response, resource="Coupon", logger=logger)
    return response.json()
