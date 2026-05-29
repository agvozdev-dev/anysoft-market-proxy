"""Именованные in-process кэши приложения (cacheout LRUCache).

Thread-safe: cacheout использует threading.Lock, поэтому безопасен
в asyncio-среде без блокировки event loop (синхронные операции get/set
выполняются мгновенно и не требуют await).

Зарезервированные префиксы ключей catalog_cache (catalog.py):
  "products:"   — список товаров
  "product:"    — детальная карточка товара
  "categories:" — список категорий
  "brands:"     — список брендов
  "filters:"    — данные коллекции

Зарезервированные префиксы ключей vendors_cache (vendors.py):
  "vendors:"              — список магазинов
  "vendor:"               — детали конкретного магазина
  "vendor:<id>:products:" — товары конкретного магазина
"""

from cacheout import LRUCache

# WooCommerce Store API: категории, товары, бренды, фильтры (TTL 5 мин)
catalog_cache: LRUCache = LRUCache(maxsize=512, ttl=300)

# Dokan: список магазинов, детали, товары продавца (TTL 5 мин)
vendors_cache: LRUCache = LRUCache(maxsize=256, ttl=300)

# wp_user_id (str) → wc_customer_id (int); TTL 1 день
customer_id_cache: LRUCache = LRUCache(maxsize=2048, ttl=86400)

# X-Cart-Session UUID (str) → WC Cart-Token (str); TTL 7 дней
cart_session_cache: LRUCache = LRUCache(maxsize=4096, ttl=604800)
