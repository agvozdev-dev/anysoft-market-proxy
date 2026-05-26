"""Pydantic-схемы для эндпоинтов заказов (/v1/orders/*)."""

from pydantic import BaseModel, Field


class ReviewRequest(BaseModel):
    product_id: int
    rating: int = Field(..., ge=1, le=5)
    review: str = Field(..., min_length=1)
    reviewer: str | None = Field(
        default=None,
        min_length=1,
        description="Отображаемое имя автора отзыва. Если не указано — используется email из JWT.",
    )
    # reviewer_email намеренно отсутствует: берётся из JWT, чтобы исключить подмену
