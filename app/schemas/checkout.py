"""Схемы запросов и ответов для маршрутов оформления заказа (/v1/checkout/*)."""

from typing import Any

from pydantic import BaseModel, EmailStr, Field


class Address(BaseModel):
    first_name: str = Field(default="", description="Имя")
    last_name: str = Field(default="", description="Фамилия")
    company: str = Field(default="", description="Компания")
    address_1: str = Field(default="", description="Улица, дом")
    address_2: str = Field(default="", description="Квартира / корпус")
    city: str = Field(default="", description="Город")
    state: str = Field(default="", description="Область / штат (код ISO)")
    postcode: str = Field(default="", description="Почтовый индекс")
    country: str = Field(default="", description="Страна (код ISO)")
    phone: str = Field(default="", description="Телефон")


class PaymentDataItem(BaseModel):
    key: str
    value: str


class CheckoutRequest(BaseModel):
    """Тело запроса POST /checkout и POST /checkout/guest.

    Структура соответствует WC Store API v1 /checkout.
    Поле email обязательно для гостевого оформления заказа.
    """

    billing_address: Address = Field(default_factory=Address)
    shipping_address: Address = Field(default_factory=Address)
    customer_note: str = Field(default="", description="Комментарий к заказу")
    payment_method: str = Field(min_length=1, description="Идентификатор способа оплаты")
    payment_data: list[PaymentDataItem] = Field(
        default_factory=list,
        description="Данные платёжного шлюза (токены, ключи и т.п.)",
    )
    # Нужен для гостевого оформления; авторизованный пользователь может не передавать
    email: EmailStr | None = Field(default=None, description="Email (обязателен для гостя)")
    extensions: dict[str, Any] = Field(
        default_factory=dict,
        description="Расширения — произвольные данные для плагинов WooCommerce",
    )
