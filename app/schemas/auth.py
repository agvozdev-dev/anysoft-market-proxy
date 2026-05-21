"""Pydantic-схемы для auth-эндпоинтов (/v1/auth/*)."""

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class RegisterRequest(BaseModel):
    """Регистрация нового пользователя. Все поля кроме email и password — необязательные."""

    email: EmailStr
    password: str = Field(min_length=1)
    first_name: str | None = None
    last_name: str | None = None
    user_login: str | None = None
    display_name: str | None = None
    nickname: str | None = None
    user_nicename: str | None = None
    user_url: str | None = None
    description: str | None = None
    locale: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    new_password: str = Field(min_length=1)
    reset_key: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    expires_in: int
    token_type: str = "Bearer"


class SuccessResponse(BaseModel):
    success: bool = True
