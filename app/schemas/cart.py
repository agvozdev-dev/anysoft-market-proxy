"""Схемы запросов для маршрутов корзины (/v1/cart/*)."""

from typing import Any

from pydantic import BaseModel, Field, field_validator


class AddItemRequest(BaseModel):
    id: int = Field(ge=1, description="ID товара (product_id)")
    quantity: int = Field(ge=1, description="Количество единиц товара")
    variation_id: int | None = Field(default=None, description="ID вариации товара")
    item_data: dict[str, Any] = Field(
        default_factory=dict,
        description="Дополнительные атрибуты позиции (variation attributes и т.п.)",
    )


class UpdateItemRequest(BaseModel):
    quantity: int = Field(ge=1, description="Новое количество единиц товара")


class ApplyCouponRequest(BaseModel):
    code: str = Field(min_length=1, description="Код купона")

    @field_validator("code")
    @classmethod
    def strip_code(cls, v: str) -> str:
        return v.strip()
