from typing import Annotated

import httpx
from fastapi import APIRouter, Depends

from app.config import settings
from app.dependencies.http_client import get_http_client
from app.schemas.common import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health_check(
    client: Annotated[httpx.AsyncClient, Depends(get_http_client)],
) -> HealthResponse:
    """Проверяет доступность сервиса и upstream WordPress."""
    try:
        response = await client.get(f"{settings.WP_BASE_URL}/wp-json/", timeout=5.0)
        upstream_ok = response.is_success
    except httpx.HTTPError:
        upstream_ok = False

    status = "ok" if upstream_ok else "degraded"
    return HealthResponse(status=status, upstream=upstream_ok)
