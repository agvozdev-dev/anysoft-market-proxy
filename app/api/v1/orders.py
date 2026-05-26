"""Orders-роутер: /v1/orders/* → WooCommerce REST API v3."""

import logging
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Query, status

from app.dependencies.customer_resolver import WcCustomerId
from app.dependencies.http_client import get_wc_read_client, get_wc_write_client
from app.dependencies.jwt_user import CurrentUser
from app.exceptions import AppError
from app.schemas.orders import ReviewRequest
from app.utils.http import pagination_meta, raise_for_upstream_error

logger = logging.getLogger(__name__)

router = APIRouter()

WcReadClient = Annotated[httpx.AsyncClient, Depends(get_wc_read_client)]
WcWriteClient = Annotated[httpx.AsyncClient, Depends(get_wc_write_client)]

_WC_ORDERS = "/wp-json/wc/v3/orders"
_WC_REVIEWS = "/wp-json/wc/v3/products/reviews"

# Статусы, из которых покупатель может отменить заказ.
# Список фиксируется здесь; при необходимости — вынести в config.
_CANCELLABLE_STATUSES: frozenset[str] = frozenset({"pending", "processing", "on-hold"})

# Статусы, допускающие отзыв на товар из заказа.
_REVIEWABLE_STATUSES: frozenset[str] = frozenset({"completed"})


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------


async def _wc_request(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> httpx.Response:
    """Запрос к WC REST v3. Сетевые ошибки → 502 UPSTREAM_ERROR."""
    try:
        return await client.request(method, path, params=params, json=body)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"WooCommerce API unreachable [{path}]: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


# ---------------------------------------------------------------------------
# Domain helper
# ---------------------------------------------------------------------------


def _guard_order_owner(order: dict[str, Any], customer_id: int) -> None:
    """Проверяет принадлежность заказа текущему покупателю.

    Возвращает 404 вместо 403, чтобы не раскрывать факт существования
    чужого заказа.
    """
    if order.get("customer_id") != customer_id:
        raise AppError(
            code="NOT_FOUND",
            message="Order not found",
            http_status=status.HTTP_404_NOT_FOUND,
        )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("")
async def list_orders(
    customer_id: WcCustomerId,
    client: WcReadClient,
    page: int = Query(default=1, ge=1, description="Номер страницы."),
    per_page: int = Query(default=20, ge=1, le=100, description="Элементов на странице."),
    order_status: Annotated[
        str | None,
        Query(alias="status", description="Фильтр по статусу (например, processing, completed)."),
    ] = None,
    orderby: Annotated[
        str,
        Query(description="Поле сортировки.", enum=["date", "id", "modified"]),
    ] = "date",
    order: Annotated[
        str,
        Query(description="Направление сортировки.", enum=["asc", "desc"]),
    ] = "desc",
) -> dict[str, Any]:
    """История заказов текущего пользователя с пагинацией."""
    params: dict[str, Any] = {
        "customer": customer_id,
        "page": page,
        "per_page": per_page,
        "orderby": orderby,
        "order": order,
    }
    if order_status:
        params["status"] = order_status

    response = await _wc_request(client, "GET", _WC_ORDERS, params=params)
    raise_for_upstream_error(response, resource="Orders", logger=logger)

    total, total_pages = pagination_meta(response)
    return {"items": response.json(), "total": total, "total_pages": total_pages}


@router.get("/{order_id}")
async def get_order(
    order_id: int,
    customer_id: WcCustomerId,
    client: WcReadClient,
) -> dict[str, Any]:
    """Детали заказа. Возвращает 404, если заказ не принадлежит пользователю."""
    response = await _wc_request(client, "GET", f"{_WC_ORDERS}/{order_id}")
    raise_for_upstream_error(response, resource="Order", logger=logger)

    order = response.json()
    _guard_order_owner(order, customer_id)
    return order


@router.post("/{order_id}/cancel")
async def cancel_order(
    order_id: int,
    customer_id: WcCustomerId,
    read_client: WcReadClient,
    write_client: WcWriteClient,
) -> dict[str, Any]:
    """Отмена заказа пользователем.

    Допустимые статусы для отмены: pending, processing, on-hold.
    """
    response = await _wc_request(read_client, "GET", f"{_WC_ORDERS}/{order_id}")
    raise_for_upstream_error(response, resource="Order", logger=logger)

    order = response.json()
    _guard_order_owner(order, customer_id)

    current_status = order.get("status", "")
    if current_status not in _CANCELLABLE_STATUSES:
        raise AppError(
            code="ORDER_NOT_CANCELLABLE",
            message=f"Order with status '{current_status}' cannot be cancelled",
            http_status=status.HTTP_409_CONFLICT,
        )

    update_response = await _wc_request(
        write_client, "PUT", f"{_WC_ORDERS}/{order_id}", body={"status": "cancelled"}
    )
    raise_for_upstream_error(update_response, resource="Order", logger=logger)

    logger.info(
        "Order %s cancelled by customer_id=%s (was: %s)",
        order_id,
        customer_id,
        current_status,
    )
    return update_response.json()


@router.get("/{order_id}/tracking")
async def get_order_tracking(
    order_id: int,
    customer_id: WcCustomerId,
    client: WcReadClient,
) -> list[Any]:
    """Трекинг-информация заказа — сырой массив meta_data из WC.

    Мобильный клиент самостоятельно извлекает нужные ключи (например,
    _tracking_number, _tracking_provider) в зависимости от плагина доставки.
    """
    response = await _wc_request(client, "GET", f"{_WC_ORDERS}/{order_id}")
    raise_for_upstream_error(response, resource="Order", logger=logger)

    order = response.json()
    _guard_order_owner(order, customer_id)
    return order.get("meta_data", [])


@router.post("/{order_id}/review", status_code=status.HTTP_201_CREATED)
async def create_order_review(
    order_id: int,
    body: ReviewRequest,
    user: CurrentUser,
    customer_id: WcCustomerId,
    read_client: WcReadClient,
    write_client: WcWriteClient,
) -> dict[str, Any]:
    """Отзыв о товаре из заказа.

    Условия: заказ в статусе completed; товар присутствует в line_items.
    reviewer_email берётся из JWT — подмена со стороны клиента невозможна.
    """
    order_response = await _wc_request(read_client, "GET", f"{_WC_ORDERS}/{order_id}")
    raise_for_upstream_error(order_response, resource="Order", logger=logger)

    order = order_response.json()
    _guard_order_owner(order, customer_id)

    if order.get("status") not in _REVIEWABLE_STATUSES:
        raise AppError(
            code="ORDER_NOT_COMPLETED",
            message="Reviews can only be submitted for completed orders",
            http_status=status.HTTP_409_CONFLICT,
        )

    product_ids = {item["product_id"] for item in order.get("line_items", [])}
    if body.product_id not in product_ids:
        raise AppError(
            code="PRODUCT_NOT_IN_ORDER",
            message="Product is not part of this order",
            http_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    review_response = await _wc_request(
        write_client,
        "POST",
        _WC_REVIEWS,
        body={
            "product_id": body.product_id,
            "review": body.review,
            "reviewer": body.reviewer or user.email,
            "reviewer_email": user.email,
            "rating": body.rating,
        },
    )
    raise_for_upstream_error(review_response, resource="Review", logger=logger)
    return review_response.json()
