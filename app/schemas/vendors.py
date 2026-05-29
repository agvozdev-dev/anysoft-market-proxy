"""Схемы для публичных Dokan-маршрутов (/v1/vendors/*)."""

from typing import Any

from pydantic import BaseModel


class VendorRegisterRequest(BaseModel):
    username: str
    email: str
    password: str
    store_name: str
    first_name: str = ""
    last_name: str = ""
    phone: str = ""
    address: dict[str, Any] = {}
