"""Низкоуровневые обёртки для запросов к Dokan REST API.

Переиспользуются в vendors.py (публичные маршруты) и vendor.py (аутентифицированные).
Сетевые ошибки нормализуются в AppError 502, чтобы вышестоящий код не знал о httpx.
"""

from typing import Any

import httpx
from fastapi import status

from app.exceptions import AppError

_DOKAN_BASE = "/wp-json/dokan/v1"


async def dokan_get(
    client: httpx.AsyncClient,
    path: str,
    *,
    token: str | None = None,
    params: dict[str, Any] | None = None,
) -> httpx.Response:
    """GET к Dokan API. При передаче token добавляет Authorization: Bearer.

    Сетевые ошибки → AppError 502 UPSTREAM_ERROR.
    """
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        return await client.get(path, headers=headers, params=params)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Dokan API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


async def dokan_post(
    client: httpx.AsyncClient,
    path: str,
    json_body: dict[str, Any],
    *,
    token: str | None = None,
) -> httpx.Response:
    """POST к Dokan API. При передаче token добавляет Authorization: Bearer.

    Сетевые ошибки → AppError 502 UPSTREAM_ERROR.
    """
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        return await client.post(path, json=json_body, headers=headers)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Dokan API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )
