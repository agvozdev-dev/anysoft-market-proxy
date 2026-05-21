"""Auth-роутер: /v1/auth/* → Simple JWT Login REST API."""

import logging
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.dependencies.http_client import get_http_client
from app.exceptions import AppError
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SuccessResponse,
    TokenResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter()

_SJL_BASE = "/wp-json/simple-jwt-login/v1"
_SJL_AUTH = f"{_SJL_BASE}/auth"
_SJL_AUTH_REFRESH = f"{_SJL_BASE}/auth/refresh"
_SJL_AUTH_REVOKE = f"{_SJL_BASE}/auth/revoke"
_SJL_USERS = f"{_SJL_BASE}/users"
_SJL_RESET_PASSWORD = f"{_SJL_BASE}/user/reset_password"

HttpClient = Annotated[httpx.AsyncClient, Depends(get_http_client)]

_bearer = HTTPBearer(auto_error=False)


async def _request_sjl(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    body: dict,
) -> httpx.Response:
    """Выполняет запрос к SJL. Сетевые ошибки → AppError с кодом UPSTREAM_ERROR."""
    try:
        return await client.request(method, path, json=body)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"SJL unreachable: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )


def _build_sjl_error(
    response: httpx.Response,
    *,
    client_4xx_status: int = status.HTTP_422_UNPROCESSABLE_ENTITY,
    client_4xx_code: str = "VALIDATION_ERROR",
) -> AppError:
    """Преобразует ошибочный ответ SJL в AppError.

    4xx SJL → client_4xx_status/client_4xx_code (настраивается на вызове).
    5xx SJL → 502 UPSTREAM_ERROR.
    """
    try:
        body = response.json()
        message = (
            body.get("data", {}).get("message")
            or body.get("error")
            or "Upstream error"
        )
    except Exception:
        message = "Upstream error"

    if response.is_client_error:
        return AppError(
            code=client_4xx_code,
            message=message,
            http_status=client_4xx_status,
        )
    return AppError(
        code="UPSTREAM_ERROR",
        message=message,
        http_status=status.HTTP_502_BAD_GATEWAY,
    )


def _extract_jwt_from_data(response: httpx.Response) -> str:
    """Извлекает JWT из { success: true, data: { jwt: '...' } }."""
    body = response.json()
    jwt_token = body.get("data", {}).get("jwt")
    if not jwt_token:
        logger.error("SJL response missing data.jwt: %s", body)
        raise AppError(
            code="UPSTREAM_ERROR",
            message="SJL did not return a JWT token",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )
    return jwt_token


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, client: HttpClient) -> TokenResponse:
    """Вход по email + password. Возвращает нормализованный токен."""
    payload = {
        "email": body.email,
        "password": body.password,
        settings.SJL_AUTH_KEY_PARAM: settings.AUTH_CODE,
    }
    response = await _request_sjl(client, "POST", _SJL_AUTH, payload)
    if not response.is_success:
        raise _build_sjl_error(
            response,
            client_4xx_status=status.HTTP_401_UNAUTHORIZED,
            client_4xx_code="UNAUTHORIZED",
        )

    access_token = _extract_jwt_from_data(response)
    return TokenResponse(
        access_token=access_token,
        refresh_token=access_token,
        expires_in=settings.SJL_JWT_TTL_SECONDS,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, client: HttpClient) -> TokenResponse:
    """Регистрация нового пользователя. Возвращает JWT созданного пользователя.

    Pass-through: все дополнительные поля из тела запроса пробрасываются в SJL.
    """
    payload = body.model_dump(exclude_none=True)
    payload[settings.SJL_AUTH_KEY_PARAM] = settings.AUTH_CODE

    response = await _request_sjl(client, "POST", _SJL_USERS, payload)
    if not response.is_success:
        try:
            message = response.json().get("data", {}).get("message", "")
        except Exception:
            message = ""

        if response.is_client_error and any(
            kw in message.lower() for kw in ("exist", "already", "duplicate")
        ):
            raise AppError(
                code="CONFLICT",
                message=message or "User with this email already exists",
                http_status=status.HTTP_409_CONFLICT,
            )
        raise _build_sjl_error(
            response,
            client_4xx_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            client_4xx_code="VALIDATION_ERROR",
        )

    sjl_body = response.json()
    jwt_token = sjl_body.get("jwt")
    if not jwt_token:
        logger.error("SJL register response missing jwt: %s", sjl_body)
        raise AppError(
            code="UPSTREAM_ERROR",
            message="SJL did not return a JWT after registration",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )

    return TokenResponse(
        access_token=jwt_token,
        refresh_token=jwt_token,
        expires_in=settings.SJL_JWT_TTL_SECONDS,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(body: RefreshRequest, client: HttpClient) -> TokenResponse:
    """Обновление access-токена. Принимает текущий (или истёкший) JWT."""
    payload = {
        "JWT": body.refresh_token,
        settings.SJL_AUTH_KEY_PARAM: settings.AUTH_CODE,
    }
    response = await _request_sjl(client, "POST", _SJL_AUTH_REFRESH, payload)
    if not response.is_success:
        raise _build_sjl_error(
            response,
            client_4xx_status=status.HTTP_401_UNAUTHORIZED,
            client_4xx_code="UNAUTHORIZED",
        )

    access_token = _extract_jwt_from_data(response)
    return TokenResponse(
        access_token=access_token,
        refresh_token=access_token,
        expires_in=settings.SJL_JWT_TTL_SECONDS,
    )


@router.post("/logout", response_model=SuccessResponse)
async def logout(
    client: HttpClient,
    creds: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer)],
) -> SuccessResponse:
    """Инвалидация текущего JWT. Токен передаётся в заголовке Authorization: Bearer <jwt>."""
    if not creds:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authorization header required",
            http_status=status.HTTP_401_UNAUTHORIZED,
        )
    payload = {settings.SJL_AUTH_KEY_PARAM: settings.AUTH_CODE}
    headers = {"Authorization": f"Bearer {creds.credentials}"}
    try:
        response = await client.post(_SJL_AUTH_REVOKE, json=payload, headers=headers)
    except httpx.RequestError as exc:
        raise AppError(
            code="UPSTREAM_ERROR",
            message=f"SJL unreachable: {exc}",
            http_status=status.HTTP_502_BAD_GATEWAY,
        )
    if not response.is_success:
        raise _build_sjl_error(
            response,
            client_4xx_status=status.HTTP_401_UNAUTHORIZED,
            client_4xx_code="UNAUTHORIZED",
        )
    return SuccessResponse()


@router.post("/forgot-password", response_model=SuccessResponse)
async def forgot_password(body: ForgotPasswordRequest, client: HttpClient) -> SuccessResponse:
    """Запрос письма для сброса пароля.

    Всегда возвращает success независимо от того, существует ли email,
    чтобы предотвратить перебор зарегистрированных адресов.
    """
    payload = {
        "email": body.email,
        settings.SJL_AUTH_KEY_PARAM: settings.AUTH_CODE,
    }
    response = await _request_sjl(client, "POST", _SJL_RESET_PASSWORD, payload)
    if response.is_server_error:
        raise _build_sjl_error(response)
    return SuccessResponse()


@router.post("/reset-password", response_model=SuccessResponse)
async def reset_password(body: ResetPasswordRequest, client: HttpClient) -> SuccessResponse:
    """Установка нового пароля по коду из письма."""
    payload = {
        "email": body.email,
        "new_password": body.new_password,
        "code": body.reset_key,
        settings.SJL_AUTH_KEY_PARAM: settings.AUTH_CODE,
    }
    response = await _request_sjl(client, "PUT", _SJL_RESET_PASSWORD, payload)
    if not response.is_success:
        raise _build_sjl_error(
            response,
            client_4xx_status=status.HTTP_400_BAD_REQUEST,
            client_4xx_code="VALIDATION_ERROR",
        )
    return SuccessResponse()
