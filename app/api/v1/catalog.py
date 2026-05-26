"""Каталог-роутер: /v1/catalog/* → WooCommerce Store API + Bridge."""

import logging
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header, Query, Request, status

from app.dependencies.http_client import get_http_client, get_store_client
from app.exceptions import AppError

logger = logging.getLogger(__name__)

router = APIRouter()

StoreClient = Annotated[httpx.AsyncClient, Depends(get_store_client)]
HttpClient = Annotated[httpx.AsyncClient, Depends(get_http_client)]

_STORE_BASE = "/wp-json/wc/store/v1"

_STORE_PRODUCTS = f"{_STORE_BASE}/products"
_STORE_CATEGORIES = f"{_STORE_BASE}/products/categories"
_STORE_BRANDS = f"{_STORE_BASE}/products/brands"
_STORE_COLLECTION_DATA = f"{_STORE_BASE}/products/collection-data"

Lang = Annotated[str | None, Header(alias="X-Lang")]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _store_get(
    client: httpx.AsyncClient,
    path: str,
    params: dict[str, Any] | None = None,
) -> httpx.Response:
    """GET к Store API. Сетевые ошибки → 502 UPSTREAM_ERROR."""
    try:
        return await client.get(path, params=params if params else None)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Store API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


def _raise_for_store_error(response: httpx.Response) -> None:
    """Бросает AppError для неуспешных ответов Store API."""
    if response.is_success:
        return
    body_preview = response.text[:200] if response.text else ""
    if response.status_code == status.HTTP_404_NOT_FOUND:
        raise AppError(
            code="NOT_FOUND",
            message="Resource not found",
            http_status=status.HTTP_404_NOT_FOUND,
        )
    if response.is_client_error:
        logger.warning(
            "Store API client error %s %s — %s",
            response.status_code,
            response.url,
            body_preview,
        )
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Store API client error {response.status_code}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )
    logger.error(
        "Store API server error %s %s — %s",
        response.status_code,
        response.url,
        body_preview,
    )
    raise AppError(
        code="UPSTREAM_ERROR",
        message=f"Store API server error {response.status_code}",
        http_status=status.HTTP_502_BAD_GATEWAY,
    )


def _params(lang: str | None, **kwargs: Any) -> dict[str, Any]:
    """Собирает словарь query-параметров, добавляя lang если передан."""
    result: dict[str, Any] = {k: v for k, v in kwargs.items() if v is not None}
    if lang:
        result["lang"] = lang
    return result


def _safe_int(value: str | None, default: int) -> int:
    """Безопасно конвертирует строку заголовка в int."""
    try:
        return int(value) if value is not None else default
    except (ValueError, TypeError):
        return default


def _pagination_meta(response: httpx.Response) -> tuple[int, int]:
    """Извлекает (total, total_pages) из заголовков X-WP-Total / X-WP-TotalPages."""
    return (
        _safe_int(response.headers.get("X-WP-Total"), 0),
        _safe_int(response.headers.get("X-WP-TotalPages"), 1),
    )


def _paginated_raw(response: httpx.Response) -> dict[str, Any]:
    """Возвращает пагинированный ответ с сырыми данными из Store API без Pydantic-валидации."""
    total, total_pages = _pagination_meta(response)
    return {"items": response.json(), "total": total, "total_pages": total_pages}


def _related_raw(data: dict[str, Any]) -> list[Any]:
    """Извлекает связанные товары из _embedded или поля related_products."""
    return (data.get("_embedded") or {}).get("related-products") or data.get(
        "related_products", []
    )


# ---------------------------------------------------------------------------
# Static routes (categories, brands, filters) — declared before parametric
# ---------------------------------------------------------------------------


@router.get(
    "/categories",
    openapi_extra={
        "parameters": [
            {
                "name": "page",
                "in": "query",
                "description": "Номер страницы. По умолчанию 1.",
                "schema": {"type": "integer", "default": 1, "minimum": 1},
            },
            {
                "name": "per_page",
                "in": "query",
                "description": "Количество элементов на странице (0–100). По умолчанию 20.",
                "schema": {"type": "integer", "default": 20, "minimum": 0, "maximum": 100},
            },
            {
                "name": "parent",
                "in": "query",
                "description": "Фильтр по ID родительской категории. 0 — корневые категории.",
                "schema": {"type": "integer"},
            },
            {
                "name": "orderby",
                "in": "query",
                "description": "Поле сортировки. Для стабильной пагинации всегда передавайте явно.",
                "schema": {"type": "string", "enum": ["name", "slug", "count"], "default": "name"},
            },
            {
                "name": "order",
                "in": "query",
                "description": "Направление сортировки.",
                "schema": {"type": "string", "enum": ["asc", "desc"], "default": "asc"},
            },
            {
                "name": "search",
                "in": "query",
                "description": "Поиск по названию категории.",
                "schema": {"type": "string"},
            },
            {
                "name": "hide_empty",
                "in": "query",
                "description": "Скрыть категории без товаров. По умолчанию true.",
                "schema": {"type": "boolean", "default": True},
            },
            {
                "name": "include",
                "in": "query",
                "description": "Белый список ID категорий (через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "exclude",
                "in": "query",
                "description": "Исключить категории по ID (через запятую).",
                "schema": {"type": "string"},
            },
        ]
    },
)
async def list_categories(
    client: StoreClient,
    request: Request,
    lang: Lang = None,
) -> dict[str, Any]:
    """Список категорий. Все query-параметры проксируются в Store API напрямую."""
    params = {**dict(request.query_params)}
    if lang:
        params["lang"] = lang
    response = await _store_get(client, _STORE_CATEGORIES, params or None)
    _raise_for_store_error(response)
    return _paginated_raw(response)


@router.get(
    "/brands",
    openapi_extra={
        "parameters": [
            {
                "name": "page",
                "in": "query",
                "description": "Номер страницы. По умолчанию 1.",
                "schema": {"type": "integer", "default": 1, "minimum": 1},
            },
            {
                "name": "per_page",
                "in": "query",
                "description": "Количество элементов на странице (0–100). По умолчанию 20.",
                "schema": {"type": "integer", "default": 20, "minimum": 0, "maximum": 100},
            },
            {
                "name": "orderby",
                "in": "query",
                "description": "Поле сортировки.",
                "schema": {"type": "string", "enum": ["name", "slug", "count"], "default": "name"},
            },
            {
                "name": "order",
                "in": "query",
                "description": "Направление сортировки.",
                "schema": {"type": "string", "enum": ["asc", "desc"], "default": "asc"},
            },
            {
                "name": "search",
                "in": "query",
                "description": "Поиск по названию бренда.",
                "schema": {"type": "string"},
            },
            {
                "name": "include",
                "in": "query",
                "description": "Белый список ID брендов (через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "exclude",
                "in": "query",
                "description": "Исключить бренды по ID (через запятую).",
                "schema": {"type": "string"},
            },
        ]
    },
)
async def list_brands(
    client: StoreClient,
    request: Request,
    lang: Lang = None,
) -> dict[str, Any]:
    """Список брендов. Graceful 404 → пустая страница (плагин может быть не установлен)."""
    params = {**dict(request.query_params)}
    if lang:
        params["lang"] = lang
    response = await _store_get(client, _STORE_BRANDS, params or None)
    if response.status_code == status.HTTP_404_NOT_FOUND:
        return {"items": [], "total": 0, "total_pages": 0}
    _raise_for_store_error(response)
    return _paginated_raw(response)


@router.get("/filters")
async def get_filters(
    client: StoreClient,
    request: Request,
    lang: Lang = None,
) -> dict[str, Any]:
    """Фильтры коллекции. Все query-параметры проксируются в Store API как есть."""
    params = dict(request.query_params)
    if lang:
        params["lang"] = lang
    response = await _store_get(client, _STORE_COLLECTION_DATA, params or None)
    _raise_for_store_error(response)
    return response.json()


# ---------------------------------------------------------------------------
# Products — /products/search MUST come before /products/{product_id}
# ---------------------------------------------------------------------------


@router.get(
    "/products",
    openapi_extra={
        "parameters": [
            {
                "name": "page",
                "in": "query",
                "description": "Номер страницы. По умолчанию 1.",
                "schema": {"type": "integer", "default": 1, "minimum": 1},
            },
            {
                "name": "per_page",
                "in": "query",
                "description": "Количество товаров на странице (0–100). По умолчанию 20.",
                "schema": {"type": "integer", "default": 20, "minimum": 0, "maximum": 100},
            },
            {
                "name": "search",
                "in": "query",
                "description": "Полнотекстовый поиск по названию и описанию.",
                "schema": {"type": "string"},
            },
            {
                "name": "slug",
                "in": "query",
                "description": "Фильтр по slug (несколько через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "orderby",
                "in": "query",
                "description": "Поле сортировки.",
                "schema": {
                    "type": "string",
                    "enum": ["date", "modified", "id", "include", "title", "slug", "price", "popularity", "rating", "menu_order", "comment_count"],
                },
            },
            {
                "name": "order",
                "in": "query",
                "description": "Направление сортировки.",
                "schema": {"type": "string", "enum": ["asc", "desc"]},
            },
            {
                "name": "category",
                "in": "query",
                "description": "Фильтр по ID или slug категории (несколько через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "category_operator",
                "in": "query",
                "description": "Оператор сравнения категорий.",
                "schema": {"type": "string", "enum": ["in", "not_in", "and"]},
            },
            {
                "name": "brand",
                "in": "query",
                "description": "Фильтр по ID или slug бренда (несколько через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "tag",
                "in": "query",
                "description": "Фильтр по ID тега.",
                "schema": {"type": "string"},
            },
            {
                "name": "on_sale",
                "in": "query",
                "description": "Только акционные товары.",
                "schema": {"type": "boolean"},
            },
            {
                "name": "featured",
                "in": "query",
                "description": "Только рекомендуемые товары.",
                "schema": {"type": "boolean"},
            },
            {
                "name": "min_price",
                "in": "query",
                "description": "Минимальная цена в минорных единицах валюты (например, 10025 = 100.25 USD).",
                "schema": {"type": "string"},
            },
            {
                "name": "max_price",
                "in": "query",
                "description": "Максимальная цена в минорных единицах валюты.",
                "schema": {"type": "string"},
            },
            {
                "name": "stock_status",
                "in": "query",
                "description": "Фильтр по статусу наличия: instock, outofstock, onbackorder.",
                "schema": {"type": "string"},
            },
            {
                "name": "type",
                "in": "query",
                "description": "Тип товара (simple, variable, grouped, external, variation).",
                "schema": {"type": "string"},
            },
            {
                "name": "sku",
                "in": "query",
                "description": "Фильтр по SKU (несколько через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "rating",
                "in": "query",
                "description": "Фильтр по рейтингу (1–5, несколько через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "catalog_visibility",
                "in": "query",
                "description": "Видимость в каталоге.",
                "schema": {"type": "string", "enum": ["any", "visible", "catalog", "search", "hidden"]},
            },
            {
                "name": "related",
                "in": "query",
                "description": "Товары, связанные с указанным ID.",
                "schema": {"type": "integer"},
            },
            {
                "name": "include",
                "in": "query",
                "description": "Белый список ID товаров (через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "exclude",
                "in": "query",
                "description": "Исключить товары по ID (через запятую).",
                "schema": {"type": "string"},
            },
            {
                "name": "offset",
                "in": "query",
                "description": "Сдвиг выборки на указанное число элементов.",
                "schema": {"type": "integer"},
            },
            {
                "name": "after",
                "in": "query",
                "description": "Товары, созданные после даты (ISO8601).",
                "schema": {"type": "string", "format": "date-time"},
            },
            {
                "name": "before",
                "in": "query",
                "description": "Товары, созданные до даты (ISO8601).",
                "schema": {"type": "string", "format": "date-time"},
            },
            {
                "name": "date_column",
                "in": "query",
                "description": "Колонка даты для фильтров after/before.",
                "schema": {"type": "string", "enum": ["date", "date_gmt", "modified", "modified_gmt"]},
            },
        ]
    },
)
async def list_products(
    client: StoreClient,
    request: Request,
    lang: Lang = None,
) -> dict[str, Any]:
    """Список товаров. Все query-параметры проксируются в Store API напрямую."""
    params = {**dict(request.query_params)}
    if lang:
        params["lang"] = lang
    response = await _store_get(client, _STORE_PRODUCTS, params or None)
    _raise_for_store_error(response)
    return _paginated_raw(response)


@router.get(
    "/products/search",
    openapi_extra={
        "parameters": [
            {
                "name": "search",
                "in": "query",
                "required": True,
                "description": "Поисковый запрос (обязателен).",
                "schema": {"type": "string", "minLength": 1},
            },
            {
                "name": "page",
                "in": "query",
                "schema": {"type": "integer", "default": 1, "minimum": 1},
            },
            {
                "name": "per_page",
                "in": "query",
                "schema": {"type": "integer", "default": 20, "minimum": 0, "maximum": 100},
            },
            {
                "name": "orderby",
                "in": "query",
                "schema": {"type": "string", "enum": ["date", "modified", "id", "title", "slug", "price", "popularity", "rating"]},
            },
            {
                "name": "order",
                "in": "query",
                "schema": {"type": "string", "enum": ["asc", "desc"]},
            },
        ]
    },
)
async def search_products(
    client: StoreClient,
    request: Request,
    lang: Lang = None,
    search: str = Query(..., min_length=1),
) -> dict[str, Any]:
    """Полнотекстовый поиск товаров. `search` обязателен; остальные параметры проксируются как есть."""
    params = {**dict(request.query_params)}
    if lang:
        params["lang"] = lang
    response = await _store_get(client, _STORE_PRODUCTS, params)
    _raise_for_store_error(response)
    return _paginated_raw(response)


@router.get("/products/{product_id}")
async def get_product(
    product_id: int,
    client: StoreClient,
    lang: Lang = None,
) -> dict[str, Any]:
    """Детальная карточка товара. Ответ Store API передаётся без изменений."""
    params = _params(lang)
    response = await _store_get(client, f"{_STORE_PRODUCTS}/{product_id}", params)
    _raise_for_store_error(response)
    return response.json()


@router.get("/products/{product_id}/related")
async def get_related_products(
    product_id: int,
    client: StoreClient,
    lang: Lang = None,
) -> list[Any]:
    """Связанные товары. Один upstream-запрос, данные извлекаются из _embedded / related_products."""
    params = _params(lang, _embed=1)
    response = await _store_get(client, f"{_STORE_PRODUCTS}/{product_id}", params)
    _raise_for_store_error(response)
    return _related_raw(response.json())


@router.get("/products/{product_id}/addons", response_model=list[dict[str, Any]])
async def get_product_addons(
    product_id: int,
    client: HttpClient,
) -> list[dict[str, Any]]:
    """Дополнения товара через Bridge-плагин. Graceful 404 → пустой список."""
    path = f"/wp-json/anysoft/v1/products/{product_id}/addons"
    try:
        response = await client.get(path)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"Bridge unreachable: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )
    if response.status_code == status.HTTP_404_NOT_FOUND:
        return []
    _raise_for_store_error(response)
    return response.json()
