"""Зависимости для HTTP-клиента приложения."""

from typing import AsyncIterator

import httpx
from fastapi import Request


async def get_http_client(request: Request) -> AsyncIterator[httpx.AsyncClient]:
    """Возвращает общий экземпляр httpx.AsyncClient, созданный в lifespan приложения."""
    client: httpx.AsyncClient = request.app.state.http_client
    yield client
