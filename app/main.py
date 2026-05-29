import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as v1_router
from app.config import settings
from app.exceptions import AppError, app_error_handler
from app.middleware.request_id import RequestIdMiddleware

# Uvicorn владеет root logger и его handlers; мы только выставляем уровень
# для своего пакета, чтобы DEBUG=true в .env реально давал debug-логи.
logging.getLogger("app").setLevel(logging.DEBUG if settings.DEBUG else logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Управление жизненным циклом приложения.

    При старте создаёт четыре httpx.AsyncClient:
    - http_client     — общий клиент без auth
    - wc_read_client  — WooCommerce REST v3, read-only ключи (Basic Auth)
    - wc_write_client — WooCommerce REST v3, write ключи (Basic Auth)
    - store_client    — WooCommerce Store API без auth (Cart-Token передаётся заголовком)
    """
    base_url = settings.WP_BASE_URL
    timeout = httpx.Timeout(settings.HTTP_TIMEOUT)

    async with (
        httpx.AsyncClient(base_url=base_url, timeout=timeout) as http_client,
        httpx.AsyncClient(
            base_url=base_url,
            auth=(settings.WC_READ_PUBLIC_KEY, settings.WC_READ_SECRET_KEY),
            timeout=timeout,
        ) as wc_read_client,
        httpx.AsyncClient(
            base_url=base_url,
            auth=(settings.WC_WRITE_PUBLIC_KEY, settings.WC_WRITE_SECRET_KEY),
            timeout=timeout,
        ) as wc_write_client,
        httpx.AsyncClient(base_url=base_url, timeout=timeout) as store_client,
    ):
        app.state.http_client = http_client
        app.state.wc_read_client = wc_read_client
        app.state.wc_write_client = wc_write_client
        app.state.store_client = store_client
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
