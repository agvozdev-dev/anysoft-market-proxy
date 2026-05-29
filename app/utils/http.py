"""Утилиты для работы с HTTP upstream-ответами.

Переиспользуются во всех роутерах для единообразной обработки ошибок
и извлечения метаданных из заголовков WP/WC.
"""

import logging
from typing import Any

import httpx

from app.exceptions import AppError


def safe_int_header(value: str | None, default: int) -> int:
    """Безопасно конвертирует значение HTTP-заголовка в int."""
    try:
        return int(value) if value is not None else default
    except (ValueError, TypeError):
        return default


def pagination_meta(response: httpx.Response) -> tuple[int, int]:
    """Извлекает (total, total_pages) из заголовков X-WP-Total / X-WP-TotalPages."""
    return (
        safe_int_header(response.headers.get("X-WP-Total"), 0),
        safe_int_header(response.headers.get("X-WP-TotalPages"), 1),
    )


def paginated_raw(response: httpx.Response) -> dict[str, Any]:
    """Возвращает пагинированный ответ {items, total, total_pages} без Pydantic-валидации."""
    total, total_pages = pagination_meta(response)
    return {"items": response.json(), "total": total, "total_pages": total_pages}


def raise_for_upstream_error(
    response: httpx.Response,
    *,
    resource: str = "Resource",
    logger: logging.Logger,
) -> None:
    """Бросает AppError для неуспешных ответов upstream API.

    - 404 → AppError NOT_FOUND 404
    - 4xx → AppError с кодом и сообщением из тела ответа; HTTP-статус сохраняется.
             Мобильный клиент получает оригинальный код/сообщение и самостоятельно
             решает, как их обработать.
    - 5xx  → AppError UPSTREAM_ERROR 502
    """
    if response.is_success:
        return

    body_preview = response.text[:200] if response.text else ""

    if response.status_code == 404:
        raise AppError(
            code="NOT_FOUND",
            message=f"{resource} not found",
            http_status=404,
        )

    if response.is_client_error:
        logger.warning(
            "Upstream client error %s %s — %s",
            response.status_code,
            response.url,
            body_preview,
        )
        try:
            body: dict[str, Any] = response.json()
            code = str(body.get("code") or "UPSTREAM_CLIENT_ERROR")
            message = str(body.get("message") or f"Upstream error {response.status_code}")
        except Exception:
            code = "UPSTREAM_CLIENT_ERROR"
            message = f"Upstream error {response.status_code}"
        raise AppError(
            code=code,
            message=message,
            http_status=response.status_code,
        )

    logger.error(
        "Upstream server error %s %s — %s",
        response.status_code,
        response.url,
        body_preview,
    )
    raise AppError(
        code="UPSTREAM_ERROR",
        message=f"Upstream server error {response.status_code}",
        http_status=502,
    )
