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
│   │   └── http_client.py    # httpx.AsyncClient singleton (lifespan)
│   └── schemas/
│       └── common.py         # ErrorResponse, HealthResponse
└── tests/
```

## Quick start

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

| Variable            | Description                                 | Default                    |
|---------------------|---------------------------------------------|----------------------------|
| `WP_BASE_URL`       | WordPress site base URL (no trailing slash) | —                          |
| `WC_KEY_READ`       | WooCommerce read consumer key               | —                          |
| `WC_KEY_SECRET_READ`| WooCommerce read consumer secret            | —                          |
| `WC_KEY_WRITE`      | WooCommerce write consumer key              | —                          |
| `WC_KEY_SECRET_WRITE`| WooCommerce write consumer secret          | —                          |
| `SJL_AUTH_CODE`     | Simple JWT Login auth code                  | —                          |
| `JWT_SECRET`        | Secret for verifying JWT signatures         | —                          |
| `REDIS_URL`         | Redis connection URL                        | `redis://localhost:6379/0` |
| `CART_MERGE_POLICY` | Cart merge strategy: `merge` or `replace`   | `merge`                    |
| `DEBUG`             | Enable debug mode                           | `False`                    |

## Endpoints

| Method | Path         | Description              |
|--------|--------------|--------------------------|
| GET    | `/v1/health` | Service + upstream health |

More routes (auth, catalog, cart, orders, vendors, profile) will be added in Phase 1+.
