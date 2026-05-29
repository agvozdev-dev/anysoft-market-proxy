"""Именованные in-process кэши приложения (cacheout LRUCache).

Thread-safe: cacheout использует threading.Lock, поэтому безопасен
в asyncio-среде без блокировки event loop (синхронные операции get/set
выполняются мгновенно и не требуют await).
"""

from cacheout import LRUCache

# wp_user_id (str) → wc_customer_id (int); TTL 1 день
customer_id_cache: LRUCache = LRUCache(maxsize=2048, ttl=86400)

# X-Cart-Session UUID (str) → WC Cart-Token (str); TTL 7 дней
cart_session_cache: LRUCache = LRUCache(maxsize=4096, ttl=604800)
