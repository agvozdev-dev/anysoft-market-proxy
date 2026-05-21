"""Зависимость: маппинг wp_user_id → wc_customer_id с кэшированием в Redis.

WooCommerce присваивает зарегистрированным пользователям ID, совпадающий с WP user ID,
однако для получения актуального customer_id (и верификации, что пользователь существует
как покупатель) мы делаем один запрос к WC REST API и кэшируем результат.

Формат Redis-ключа: wc_customer:{wp_user_id}
TTL кэша: настраивается через CUSTOMER_ID_TTL_SECONDS (по умолчанию 1 день).

Защита от thundering herd:
  При одновременных запросах от одного пользователя только первый выполняет обращение
  к WooCommerce API. Остальные ждут снятия Redis-блокировки и читают уже записанный ID.

Идентификатор пользователя берётся из поля `sub` JWT-токена, которое Simple JWT Login
выставляет равным строковому представлению WP user ID (положительное целое число).
"""

import logging
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import settings
from app.dependencies.http_client import get_wc_read_client
from app.dependencies.jwt_user import CurrentUser
from app.dependencies.redis_client import get_redis

logger = logging.getLogger(__name__)

_REDIS_KEY_PREFIX = "wc_customer"
_LOCK_PREFIX = "lock:wc_customer"
_LOCK_TIMEOUT = 10  # секунд — максимальное время ожидания блокировки
_WC_CUSTOMERS_PATH = "/wp-json/wc/v3/customers/{user_id}"


def _redis_key(wp_user_id: str) -> str:
    return f"{_REDIS_KEY_PREFIX}:{wp_user_id}"


def _lock_key(wp_user_id: str) -> str:
    return f"{_LOCK_PREFIX}:{wp_user_id}"


def _validate_wp_user_id(sub: str) -> str:
    """Проверяет, что JWT sub является положительным целым числом (WP user ID).

    Simple JWT Login кладёт в sub строковый WP user ID. Если плагин настроен
    иначе (email и т.д.) — лучше упасть с понятной ошибкой, чем получить 404
    от WooCommerce API.

    Raises:
        HTTPException 400 — если sub не является числовым идентификатором > 0.
    """
    if not sub.isdigit() or sub == "0":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="JWT sub is not a valid numeric user ID",
        )
    return sub


async def _fetch_customer_id(wc_read_client: httpx.AsyncClient, wp_user_id: str) -> int:
    """Запросить WooCommerce REST API и вернуть wc_customer_id.

    Raises:
        HTTPException 404 — если покупатель не найден в WooCommerce.
        HTTPException 502 — если WooCommerce API недоступен или вернул ошибку.
    """
    url = _WC_CUSTOMERS_PATH.format(user_id=wp_user_id)
    try:
        response = await wc_read_client.get(url)
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"WooCommerce API unreachable: {exc}",
        )

    if response.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer account not found",
        )

    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"WooCommerce API returned {exc.response.status_code} for customer lookup",
        )

    data = response.json()
    customer_id: int | None = data.get("id")
    if customer_id is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="WooCommerce API returned customer without an id field",
        )
    return customer_id


async def resolve_customer_id(
    user: CurrentUser,
    redis: Annotated[Redis, Depends(get_redis)],
    wc_read_client: Annotated[httpx.AsyncClient, Depends(get_wc_read_client)],
) -> int:
    """Resolve wp_user_id из JWT → wc_customer_id, кэшируя результат в Redis.

    Возвращает целочисленный WooCommerce customer ID.

    Raises:
        HTTPException 400 — если JWT sub не является числовым user ID.
        HTTPException 404 — если пользователь не является покупателем WooCommerce.
        HTTPException 502 — если WooCommerce API недоступен.
        HTTPException 503 — если Redis недоступен.
    """
    wp_user_id = _validate_wp_user_id(user.sub)
    key = _redis_key(wp_user_id)

    try:
        cached = await redis.get(key)
    except RedisError as exc:
        logger.error("Redis GET failed for key %s: %s", key, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cache unavailable",
        )

    if cached:
        return int(cached)

    # Защита от thundering herd: только один запрос к WooCommerce API на wp_user_id.
    async with redis.lock(_lock_key(wp_user_id), timeout=_LOCK_TIMEOUT):
        # Повторная проверка после получения блокировки — другой корутин мог уже записать ID.
        try:
            cached = await redis.get(key)
        except RedisError as exc:
            logger.error("Redis GET (post-lock) failed for key %s: %s", key, exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Cache unavailable",
            )

        if cached:
            return int(cached)

        logger.info("Cache miss for wp_user_id=%s, fetching from WooCommerce API", wp_user_id)
        customer_id = await _fetch_customer_id(wc_read_client, wp_user_id)

        try:
            await redis.set(key, str(customer_id), ex=settings.CUSTOMER_ID_TTL_SECONDS)
        except RedisError as exc:
            logger.warning(
                "Redis SET failed for key %s: %s — returning customer_id without caching",
                key,
                exc,
            )

        return customer_id


WcCustomerId = Annotated[int, Depends(resolve_customer_id)]
