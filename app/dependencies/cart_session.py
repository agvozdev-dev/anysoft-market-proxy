"""Зависимость: маппинг X-Cart-Session (uuid мобильного клиента) → Cart-Token (Store API).

Жизненный цикл Cart-Token:
- Store API возвращает Cart-Token в заголовке ответа при первом обращении к /wc/store/v1/cart.
- Токен привязан к анонимной сессии корзины на стороне WooCommerce.
- Мы кэшируем пару session_id → cart_token в Redis, чтобы не пересоздавать корзину при
  каждом запросе от мобильного приложения.

Формат Redis-ключа: cart_token:{session_id}
TTL кэша: настраивается через CART_TOKEN_TTL_SECONDS (по умолчанию 7 дней).

Защита от race condition:
  При одновременных запросах с одинаковым session_id только первый выполняет обращение
  к Store API. Остальные ждут снятия Redis-блокировки и читают уже записанный токен.
"""

import logging
import uuid as _uuid
from typing import Annotated

import httpx
from fastapi import Depends, Header, HTTPException, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import settings
from app.dependencies.http_client import get_store_client
from app.dependencies.redis_client import get_redis

logger = logging.getLogger(__name__)

_STORE_CART_PATH = "/wp-json/wc/store/v1/cart"
_REDIS_KEY_PREFIX = "cart_token"
_LOCK_PREFIX = "lock:cart_token"
_LOCK_TIMEOUT = 10  # секунд — максимальное время ожидания блокировки


def _redis_key(session_id: str) -> str:
    return f"{_REDIS_KEY_PREFIX}:{session_id}"


def _lock_key(session_id: str) -> str:
    return f"{_LOCK_PREFIX}:{session_id}"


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
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Store API returned {exc.response.status_code} while creating cart session",
        )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Store API unreachable: {exc}",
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
    redis: Annotated[Redis, Depends(get_redis)],
    store_client: Annotated[httpx.AsyncClient, Depends(get_store_client)],
) -> str:
    """Resolve X-Cart-Session → Cart-Token, кэшируя результат в Redis.

    Возвращает строку Cart-Token, готовую к передаче в заголовке запросов к Store API.

    Raises:
        HTTPException 422 — если заголовок X-Cart-Session отсутствует или не является UUID.
        HTTPException 502 — если Store API недоступен или не вернул Cart-Token.
        HTTPException 503 — если Redis недоступен.
    """
    session_id = _validate_session_id(x_cart_session)
    key = _redis_key(session_id)

    try:
        cached = await redis.get(key)
    except RedisError as exc:
        logger.error("Redis GET failed for key %s: %s", key, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cache unavailable",
        )

    if cached:
        return cached

    # Защита от thundering herd: только один запрос к Store API на session_id.
    async with redis.lock(_lock_key(session_id), timeout=_LOCK_TIMEOUT):
        # Повторная проверка после получения блокировки — другой корутин мог уже записать токен.
        try:
            cached = await redis.get(key)
        except RedisError as exc:
            logger.error("Redis GET (post-lock) failed for key %s: %s", key, exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Cache unavailable",
            )

        if cached:
            return cached

        logger.info("Cache miss for cart session %s, fetching from Store API", session_id[:8])
        cart_token = await _fetch_new_cart_token(store_client)

        try:
            await redis.set(key, cart_token, ex=settings.CART_TOKEN_TTL_SECONDS)
        except RedisError as exc:
            logger.warning("Redis SET failed for key %s: %s — returning token without caching", key, exc)

        return cart_token


CartToken = Annotated[str, Depends(get_cart_token)]
