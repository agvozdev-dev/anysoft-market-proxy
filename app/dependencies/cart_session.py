"""Зависимость: маппинг X-Cart-Session (uuid мобильного клиента) → Cart-Token (Store API).

Жизненный цикл Cart-Token:
- Store API возвращает Cart-Token в заголовке ответа при первом обращении к /wc/store/v1/cart.
- Токен привязан к анонимной сессии корзины на стороне WooCommerce.
- Мы кэшируем пару session_id → cart_token в памяти (cacheout LRUCache, TTL 7 дней),
  чтобы не пересоздавать корзину при каждом запросе от мобильного приложения.
"""

import logging
import uuid as _uuid
from typing import Annotated

import httpx
from fastapi import Depends, Header, HTTPException, status

from app.cache import cart_session_cache
from app.dependencies.http_client import get_store_client

logger = logging.getLogger(__name__)

_STORE_CART_PATH = "/wp-json/wc/store/v1/cart"


def _validate_session_id(raw: str) -> str:
    """Проверяет, что значение X-Cart-Session является корректным UUID.

    Raises:
        HTTPException 422 — если формат не соответствует UUID.
    """
    try:
        return str(_uuid.UUID(raw))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="X-Cart-Session must be a valid UUID",
        )


async def _fetch_new_cart_token(store_client: httpx.AsyncClient) -> str:
    """Обратиться к Store API без Cart-Token и получить новый токен из заголовка ответа."""
    try:
        response = await store_client.get(_STORE_CART_PATH)
        response.raise_for_status()
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Store API unreachable: {exc}",
        )
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Store API returned {exc.response.status_code} while creating cart session",
        )

    cart_token = response.headers.get("Cart-Token")
    if not cart_token:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Store API did not return a Cart-Token header",
        )
    return cart_token


async def get_cart_token(
    x_cart_session: Annotated[str, Header(alias="X-Cart-Session")],
    store_client: Annotated[httpx.AsyncClient, Depends(get_store_client)],
) -> str:
    """Resolve X-Cart-Session → Cart-Token, кэшируя результат в памяти.

    Возвращает строку Cart-Token, готовую к передаче в заголовке запросов к Store API.

    Raises:
        HTTPException 422 — если заголовок X-Cart-Session отсутствует или не является UUID.
        HTTPException 502 — если Store API недоступен или не вернул Cart-Token.
    """
    session_id = _validate_session_id(x_cart_session)

    cached: str | None = cart_session_cache.get(session_id)
    if cached is not None:
        logger.debug("Cache hit for cart session %s", session_id[:8])
        return cached

    logger.info("Cache miss for cart session %s, fetching from Store API", session_id[:8])
    cart_token = await _fetch_new_cart_token(store_client)
    cart_session_cache.set(session_id, cart_token)
    return cart_token


CartToken = Annotated[str, Depends(get_cart_token)]
