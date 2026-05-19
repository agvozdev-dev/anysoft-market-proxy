from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    WP_BASE_URL: str = "https://example.com"

    WC_KEY_READ: str = ""
    WC_KEY_SECRET_READ: str = ""

    WC_KEY_WRITE: str = ""
    WC_KEY_SECRET_WRITE: str = ""

    SJL_AUTH_CODE: str = ""

    JWT_SECRET: str = "change_me_to_a_strong_random_secret"

    REDIS_URL: str = "redis://localhost:6379/0"

    CART_MERGE_POLICY: Literal["merge", "replace"] = "merge"

    DEBUG: bool = False


settings = Settings()
