"""Pydantic-схемы для каталога (/v1/catalog/*)."""

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, RootModel, field_validator

__all__ = [
    "PriceData",
    "ProductImage",
    "CategoryRef",
    "AddToCart",
    "AttributeTerm",
    "ProductAttribute",
    "ProductSummary",
    "ProductDetail",
    "Category",
    "Brand",
    "CollectionFilters",
    "Paginated",
    "PaginatedProducts",
]

ItemT = TypeVar("ItemT")


class Paginated(BaseModel, Generic[ItemT]):
    """Страница любого ресурса с метаданными пагинации.

    `total` и `total_pages` извлекаются из заголовков
    `X-WP-Total` / `X-WP-TotalPages` ответа Store API.
    """

    items: list[ItemT]
    total: int
    total_pages: int


class PriceData(BaseModel):
    """Ценовые данные из объекта `prices` Store API.

    Все суммы — строки в минорных единицах валюты (копейки/центы),
    как возвращает WooCommerce Store API v1.
    """

    price: str
    regular_price: str
    sale_price: str
    currency_code: str
    currency_minor_unit: int
    currency_prefix: str
    currency_suffix: str


class ProductImage(BaseModel):
    """Изображение товара.

    `srcset` — CSS srcset строка вида `"url1 800w, url2 300w"`,
    как возвращает WooCommerce Store API (не список объектов).
    `sizes` — CSS sizes строка, опциональна.
    """

    id: int
    src: str
    thumbnail: str
    srcset: str = ""
    sizes: str = ""
    alt: str


class CategoryRef(BaseModel):
    """Облегчённая ссылка на категорию внутри товара (без вложенных данных)."""

    id: int
    name: str
    slug: str


class AddToCart(BaseModel):
    """Параметры добавления товара в корзину из Store API.

    `purchasable=False` означает, что товар нельзя купить напрямую
    (например, товар-группа или товар без цены).
    """

    url: str
    minimum_quantity: int = 1
    maximum_quantity: int | None = None
    multiple_of: int = 1
    purchasable: bool = True
    quantity_limit: int | None = None


class AttributeTerm(BaseModel):
    """Одно значение атрибута товара (например, цвет «Красный» или размер «XL»)."""

    id: int
    name: str
    slug: str


class ProductAttribute(BaseModel):
    """Атрибут товара с набором доступных значений.

    `has_variations=True` означает, что по этому атрибуту существуют вариации.
    """

    id: int
    name: str
    slug: str
    has_variations: bool
    terms: list[AttributeTerm]


class ProductSummary(BaseModel):
    """Карточка товара для списков (каталог, поиск, подборки).

    Содержит всё необходимое для отображения плитки товара без дополнительных запросов.
    `add_to_cart=None` — товар не поддерживает прямую покупку (вариативный, составной и т.п.).
    """

    id: int
    name: str
    slug: str
    short_description: str = ""
    sku: str = ""
    prices: PriceData
    images: list[ProductImage]
    categories: list[CategoryRef]
    average_rating: str
    review_count: int
    on_sale: bool
    is_in_stock: bool
    add_to_cart: AddToCart | None = None


class ProductDetail(ProductSummary):
    """Полная карточка товара для экрана детального просмотра.

    Расширяет `ProductSummary` полным описанием, атрибутами и вариациями.
    `related_products` содержит только ID — загружать через `GET /catalog/products/{id}`
    чтобы не раздувать payload.
    """

    description: str = ""
    attributes: list[ProductAttribute] = []
    variations: list[int] = []
    related_products: list[int] = []


class Category(BaseModel):
    """Категория товаров WooCommerce.

    `parent=None` означает корневую категорию
    (WooCommerce возвращает `0`, нормализуем в `None`).
    """

    id: int
    name: str
    slug: str
    description: str
    parent: int | None = None
    count: int
    image: ProductImage | None = None

    @field_validator("parent", mode="before")
    @classmethod
    def zero_to_none(cls, v: Any) -> int | None:
        return None if v == 0 else v


class Brand(BaseModel):
    """Бренд товара (плагин Brands для WooCommerce).

    `image=None` — бренд создан без логотипа.
    """

    id: int
    name: str
    slug: str
    count: int
    image: ProductImage | None = None


class CollectionFilters(RootModel[dict[str, Any]]):
    """Pass-through ответа `/wc/store/v1/products/collection-data`.

    Структура зависит от установленных WP-плагинов и конфигурации фильтров,
    поэтому схема не фиксирована — данные прокидываются «как есть».
    """


PaginatedProducts = Paginated[ProductSummary]
"""Страница товаров — обратно совместимый алиас для Paginated[ProductSummary]."""
