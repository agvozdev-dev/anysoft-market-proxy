"""Зависимость для Redis-клиента приложения."""

from redis.asyncio import Redis
from fastapi import Request


async def get_redis(request: Request) -> Redis:
    """Получить экземпляр Redis-клиента."""
    return request.app.state.redis
