# AnySoftMarketProxy

FastAPI proxy service that bridges a frontend to a WordPress / WooCommerce backend.

## Stack

- **Python 3.12+**
- **FastAPI** — async web framework
- **httpx** — async HTTP client for upstream requests
- **Pydantic Settings** — environment-based configuration
- **Redis** — cart-session storage (Phase 1+)
- **Uvicorn** — ASGI server

## Project structure

```
AnySoftMarketProxy/
├── app/
│   ├── main.py               # FastAPI app, lifespan, CORS, middleware
│   ├── config.py             # Pydantic Settings (env vars)
│   ├── exceptions.py         # Unified error format { code, message, details }
│   ├── middleware/
│   │   └── request_id.py     # X-Request-ID header middleware
│   ├── api/
│   │   └── v1/
│   │       ├── router.py     # Aggregates all v1 routers
│   │       └── health.py     # GET /v1/health
│   ├── dependencies/
│   │   ├── http_client.py    # httpx.AsyncClient DI (generic, wc_read, wc_write, store)
│   │   ├── redis_client.py   # Redis asyncio DI
│   │   ├── jwt_user.py       # Bearer JWT validation → current user
│   │   ├── cart_session.py   # cart_session_id → Cart-Token (via Store API + Redis)
│   │   └── customer_resolver.py  # wp_user_id → wc_customer_id (cached in Redis)
│   └── schemas/
│       └── common.py         # ErrorResponse, HealthResponse
└── tests/
```

## Quick start

### Docker (recommended)

```bash
cp .env.example .env   # fill in your values
docker compose up --build
```

`REDIS_URL` is automatically set to `redis://redis:6379/0` inside the compose network — no manual change needed.

### Local (venv)

Requires a Redis instance running on `localhost:6379`.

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

| Variable        | Description                                 | Default                    |
|-----------------|---------------------------------------------|----------------------------|
| `WP_BASE_URL`   | WordPress site base URL (no trailing slash) | —                          |
| `WC_READ_PUBLIC_KEY`   | WooCommerce read consumer key               | —                          |
| `WC_READ_SECRET_KEY`| WooCommerce read consumer secret            | —                          |
| `WC_WRITE_PUBLIC_KEY`  | WooCommerce write consumer key              | —                          |
| `WC_WRITE_SECRET_KEY`| WooCommerce write consumer secret          | —                          |
| `AUTH_CODE`     | Simple JWT Login auth code                  | —                          |
| `JWT_VERIFICATION_KEY`    | Secret for verifying JWT signatures         | —                          |
| `REDIS_URL`     | Redis connection URL                        | `redis://localhost:6379/0` |
| `CART_MERGE_POLICY` | Cart merge strategy: `merge` or `replace`   | `merge`                    |
| `DEBUG`         | Enable debug mode                           | `False`                    |

## Endpoints

| Method | Path         | Description              |
|--------|--------------|--------------------------|
| GET    | `/v1/health` | Service + upstream health |

More routes (auth, catalog, cart, orders, vendors, profile) will be added in Phase 1+.
