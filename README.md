# AnySoftMarketProxy

FastAPI proxy service that bridges a mobile frontend to a WordPress / WooCommerce + Dokan backend.

## Stack

- **Python 3.12+**
- **FastAPI** — async web framework
- **httpx** — async HTTP client for upstream requests
- **Pydantic Settings** — environment-based configuration
- **PyJWT** — JWT signature verification
- **cacheout** — in-process LRU cache (replaces Redis for TTL caching)
- **Uvicorn** — ASGI server

## WordPress plugins required

| Plugin | Purpose |
|---|---|
| WooCommerce | Catalog, cart, checkout, orders |
| Dokan + Dokan Pro | Vendor management, vendor dashboard |
| Simple JWT Login | Authentication, registration, password reset |

## Project structure

```
AnySoftMarketProxy/
├── app/
│   ├── main.py                     # FastAPI app, lifespan, CORS, middleware
│   ├── config.py                   # Pydantic Settings (env vars)
│   ├── cache.py                    # Named in-process LRU caches (cacheout)
│   ├── exceptions.py               # Unified error format { code, message, details }
│   ├── middleware/
│   │   └── request_id.py           # X-Request-ID header middleware
│   ├── api/v1/
│   │   ├── router.py               # Aggregates all v1 routers
│   │   ├── health.py               # GET /v1/health
│   │   ├── auth.py                 # POST /v1/auth/*
│   │   ├── catalog.py              # GET /v1/catalog/*
│   │   ├── orders.py               # GET/POST /v1/orders/*
│   │   ├── vendors.py              # GET/POST /v1/vendors/* (public, Dokan)
│   │   ├── vendor.py               # GET /v1/vendor/* (authenticated, JWT forwarded)
│   │   ├── cart.py                 # GET/POST/PUT/DELETE /v1/cart/*
│   │   └── checkout.py             # GET/POST /v1/checkout/*
│   ├── dependencies/
│   │   ├── http_client.py          # httpx.AsyncClient DI (generic, wc_read, wc_write, store)
│   │   ├── jwt_user.py             # Bearer JWT validation → CurrentUser
│   │   ├── cart_session.py         # X-Cart-Session UUID → WC Cart-Token (cacheout, TTL 7d)
│   │   └── customer_resolver.py    # wp_user_id → wc_customer_id (cacheout, TTL 1d)
│   ├── schemas/
│   │   ├── common.py               # ErrorResponse, HealthResponse
│   │   ├── auth.py                 # Login/Register/Refresh/Reset request+response
│   │   ├── catalog.py              # Catalog schemas
│   │   ├── orders.py               # Order/review schemas
│   │   ├── vendors.py              # VendorRegisterRequest
│   │   ├── cart.py                 # AddItemRequest, UpdateItemRequest, ApplyCouponRequest
│   │   └── checkout.py             # CheckoutRequest
│   └── utils/
│       ├── http.py                 # paginated_raw, pagination_meta, raise_for_upstream_error
│       └── dokan.py                # Dokan API GET/POST helpers
└── tests/
```

### Caches (`app/cache.py`)

| Cache instance | Key prefixes | TTL | maxsize |
|---|---|---|---|
| `catalog_cache` | `products:`, `product:`, `categories:`, `brands:`, `filters:` | 5 min | 512 |
| `vendors_cache` | `vendors:`, `vendor:`, `vendor:<id>:products:` | 5 min | 256 |
| `customer_id_cache` | wp_user_id → wc_customer_id | 1 day | 2048 |
| `cart_session_cache` | X-Cart-Session UUID → WC Cart-Token | 7 days | 4096 |
| `checkout_cache` | `shipping_methods`, `payment_methods` | 5 min | 8 |

All caches are thread-safe (cacheout uses `threading.Lock`) and compatible with asyncio without blocking the event loop.

## Quick start

### Local (venv)

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # fill in your values
uvicorn app.main:app --reload
```

The API will be available at `http://localhost:8000`.  
Interactive docs: `http://localhost:8000/docs`

## Environment variables

| Variable | Description | Default |
|---|---|---|
| `WP_BASE_URL` | WordPress site base URL (no trailing slash) | `https://example.com` |
| `WC_READ_PUBLIC_KEY` | WooCommerce read consumer key | — |
| `WC_READ_SECRET_KEY` | WooCommerce read consumer secret | — |
| `WC_WRITE_PUBLIC_KEY` | WooCommerce write consumer key | — |
| `WC_WRITE_SECRET_KEY` | WooCommerce write consumer secret | — |
| `AUTH_CODE` | Simple JWT Login auth code | — |
| `SJL_AUTH_KEY_PARAM` | Parameter name for the auth code in SJL requests | `AUTH_KEY` |
| `JWT_VERIFICATION_KEY` | Secret for verifying JWT signatures (must match SJL decryption key) | `change_me_to_a_strong_random_secret` |
| `SJL_JWT_TTL_SECONDS` | Access token lifetime in seconds (must match SJL "JWT time to live") | `3600` |
| `CART_MERGE_POLICY` | Cart merge strategy: `merge` or `replace` | `merge` |
| `HTTP_TIMEOUT` | Upstream request timeout in seconds | `30.0` |
| `DEBUG` | Enable debug logging | `False` |

## Endpoints

### Health

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/v1/health` | — | Service + upstream health check |

### Auth (`/v1/auth`)

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/v1/auth/login` | — | Login with email + password → `TokenResponse` |
| POST | `/v1/auth/register` | — | Register new user → `TokenResponse` |
| POST | `/v1/auth/refresh` | — | Refresh access token |
| POST | `/v1/auth/logout` | Bearer JWT | Revoke current JWT |
| POST | `/v1/auth/forgot-password` | — | Send password reset email |
| POST | `/v1/auth/reset-password` | — | Set new password using reset code |

### Catalog (`/v1/catalog`)

| Method | Path | Auth | Cache TTL | Description |
|---|---|---|---|---|
| GET | `/v1/catalog/categories` | — | 5 min | Product categories (paginated, pass-through) |
| GET | `/v1/catalog/brands` | — | 10 min | Brands (paginated; graceful 404 if plugin absent) |
| GET | `/v1/catalog/filters` | — | 2 min | Collection filter data |
| GET | `/v1/catalog/products` | — | 5 min | Product list (paginated, full filter support) |
| GET | `/v1/catalog/products/search` | — | — | Full-text product search (`search` required) |
| GET | `/v1/catalog/products/{id}` | — | 5 min | Product detail card |
| GET | `/v1/catalog/products/{id}/related` | — | 5 min | Related products list |

All catalog endpoints support `X-Lang` header for WPML/Polylang language switching.

### Vendors — public (`/v1/vendors`)

Backed by Dokan REST API v1. No authentication required.

| Method | Path | Auth | Cache TTL | Description |
|---|---|---|---|---|
| GET | `/v1/vendors/` | — | 5 min | List all vendor stores (paginated) |
| GET | `/v1/vendors/{id}` | — | 5 min | Vendor store detail |
| GET | `/v1/vendors/{id}/products` | — | 5 min | Vendor's public products (paginated) |
| GET | `/v1/vendors/{id}/reviews` | — | — | Vendor reviews (paginated) |
| POST | `/v1/vendors/register` | WC write keys | — | Register a new vendor store |

### Vendor — management (`/v1/vendor`)

Backed by Dokan REST API v1. Requires Bearer JWT. The incoming JWT is forwarded directly to Dokan — Simple JWT Login + Dokan Pro authenticate the user by the passed token.

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/v1/vendor/dashboard` | Bearer JWT | Vendor dashboard summary (sales stats, balances) |
| GET | `/v1/vendor/products` | Bearer JWT | Vendor's own product list (paginated) |

### Cart (`/v1/cart`)

Backed by WooCommerce Store API v1. All routes require `X-Cart-Session: <uuid>` header. The proxy maintains a session-uuid → Cart-Token mapping in `cart_session_cache` (TTL 7 days).

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/v1/cart` | X-Cart-Session | Current cart state |
| POST | `/v1/cart/items` | X-Cart-Session | Add item to cart |
| PUT | `/v1/cart/items/{key}` | X-Cart-Session | Update item quantity |
| DELETE | `/v1/cart/items/{key}` | X-Cart-Session | Remove item from cart |
| POST | `/v1/cart/coupon` | X-Cart-Session | Apply coupon code |
| DELETE | `/v1/cart/coupon` | X-Cart-Session | Remove coupon (`?code=...`) |

### Checkout (`/v1/checkout`)

Backed by WooCommerce Store API v1 and WC REST API v3.

| Method | Path | Auth | Cache TTL | Description |
|---|---|---|---|---|
| GET | `/v1/checkout/shipping-methods` | — | 5 min | Aggregated shipping zones + enabled methods |
| GET | `/v1/checkout/payment-methods` | — | 5 min | Active payment gateways |
| POST | `/v1/checkout` | Bearer JWT + X-Cart-Session | — | Place order (authenticated user) |
| POST | `/v1/checkout/guest` | X-Cart-Session | — | Place order as guest (`email` required) |

### Orders (`/v1/orders`)

Backed by WooCommerce REST API v3. All routes require Bearer JWT.

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/v1/orders` | Bearer JWT | Order history (paginated, filterable by status) |
| GET | `/v1/orders/{id}` | Bearer JWT | Order details (404 if not owned by current user) |
| POST | `/v1/orders/{id}/cancel` | Bearer JWT | Cancel order (allowed statuses: pending, processing, on-hold) |
| GET | `/v1/orders/{id}/tracking` | Bearer JWT | Raw `meta_data` array for tracking info |
| POST | `/v1/orders/{id}/review` | Bearer JWT | Submit product review (order must be completed) |

## Error format

All errors follow a unified JSON structure:

```json
{
  "code": "NOT_FOUND",
  "message": "Order not found",
  "details": null
}
```

Every response includes an `X-Request-ID` header for tracing.
