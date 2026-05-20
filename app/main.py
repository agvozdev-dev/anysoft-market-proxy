from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as v1_router
from app.config import settings
from app.exceptions import AppError, app_error_handler
from app.middleware.request_id import RequestIdMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Управление жизненным циклом приложения.

    При старте создаёт общий httpx.AsyncClient и сохраняет его в app.state.http_client,
    чтобы все роутеры могли получить его через DI-зависимость get_http_client.
    При остановке клиент закрывается, освобождая все соединения.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        app.state.http_client = client
        yield


def create_app() -> FastAPI:
    """Создать экземпляр FastAPI."""
    app = FastAPI(
        title="AnySoftMarketProxy",
        debug=settings.DEBUG,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestIdMiddleware)

    app.include_router(v1_router)

    app.add_exception_handler(AppError, app_error_handler)

    return app


app = create_app()
