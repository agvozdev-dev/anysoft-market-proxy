"""Зависимости для HTTP-клиентов приложения."""

from typing import AsyncIterator

import httpx
from fastapi import Request


async def get_http_client(request: Request) -> AsyncIterator[httpx.AsyncClient]:
    """Общий клиент без auth."""
    yield request.app.state.http_client


async def get_wc_read_client(request: Request) -> AsyncIterator[httpx.AsyncClient]:
    """WooCommerce REST v3 — read-only ключи (Basic Auth)."""
    yield request.app.state.wc_read_client


async def get_wc_write_client(request: Request) -> AsyncIterator[httpx.AsyncClient]:
    """WooCommerce REST v3 — write ключи (Basic Auth)."""
    yield request.app.state.wc_write_client


async def get_store_client(request: Request) -> AsyncIterator[httpx.AsyncClient]:
    """WooCommerce Store API — без auth; Cart-Token передаётся заголовком."""
    yield request.app.state.store_client
