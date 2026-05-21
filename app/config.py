from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    WP_BASE_URL: str = "https://example.com"

    WC_READ_PUBLIC_KEY: str = ""
    WC_READ_SECRET_KEY: str = ""

    WC_WRITE_PUBLIC_KEY: str = ""
    WC_WRITE_SECRET_KEY: str = ""

    AUTH_CODE: str = ""
    SJL_AUTH_KEY_PARAM: str = "AUTH_KEY"

    JWT_VERIFICATION_KEY: str = "change_me_to_a_strong_random_secret"
    SJL_JWT_TTL_SECONDS: int = 3600

    REDIS_URL: str = "redis://localhost:6379/0"

    CART_MERGE_POLICY: Literal["merge", "replace"] = "merge"
    CART_TOKEN_TTL_SECONDS: int = 60 * 60 * 24 * 7  # 7 дней
    CUSTOMER_ID_TTL_SECONDS: int = 60 * 60 * 24  # 1 день

    HTTP_TIMEOUT: float = 30.0

    DEBUG: bool = False


settings = Settings()
