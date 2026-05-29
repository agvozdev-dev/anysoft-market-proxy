"""JWT-аутентификация: dependency get_current_user для защищённых routes."""

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import settings

bearer_scheme = HTTPBearer()

_WWW_AUTH = {"WWW-Authenticate": "Bearer"}


class TokenPayload(BaseModel):
    id: str
    email: str
    exp: int
    iat: int | None = None
    # Исходный Bearer-токен; не из payload JWT, устанавливается зависимостью get_current_user.
    # Нужен для проброса в downstream API (Dokan, WC Store checkout) без повторного вызова HTTPBearer.
    raw_token: str = ""


async def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials, Security(bearer_scheme)],
) -> TokenPayload:
    """Проверяет Bearer-токен (HS256) и возвращает типизированный payload.

    Raises HTTPException 401 при истёкшем или невалидном токене.
    """
    try:
        raw = jwt.decode(
            creds.credentials,
            settings.JWT_VERIFICATION_KEY,
            algorithms=["HS256"],
            options={"require": ["exp"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired",
            headers=_WWW_AUTH,
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers=_WWW_AUTH,
        )
    return TokenPayload(**raw, raw_token=creds.credentials)


CurrentUser = Annotated[TokenPayload, Depends(get_current_user)]
