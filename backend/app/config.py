from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- TikTok Partner app ---
    # Short names (APP_KEY, APP_SECRET, AUTH_URL, REDIRECT_URI) are accepted too, matching the original auth script.
    tiktok_app_key: str = Field(default="", validation_alias=AliasChoices("TIKTOK_APP_KEY", "APP_KEY"))
    tiktok_app_secret: str = Field(default="", validation_alias=AliasChoices("TIKTOK_APP_SECRET", "APP_SECRET"))
    tiktok_service_id: str = ""
    # Full seller authorization link from Partner Center (…/open/authorize?service_id=…). Takes precedence.
    tiktok_auth_url: str = Field(default="", validation_alias=AliasChoices("TIKTOK_AUTH_URL", "AUTH_URL"))
    # Redirect URL registered in Partner Center; the callback server listens on its port and path.
    tiktok_redirect_uri: str = Field(default="", validation_alias=AliasChoices("TIKTOK_REDIRECT_URI", "REDIRECT_URI"))
    tiktok_api_base: str = "https://open-api.tiktokglobalshop.com"
    tiktok_auth_base: str = "https://auth.tiktok-shops.com"
    # Global/SEA sellers. US sellers: https://services.us.tiktokshop.com/open/authorize
    tiktok_authorize_url: str = "https://services.tiktokshop.com/open/authorize"
    tiktok_analytics_version: str = "202509"

    # --- Infra ---
    database_url: str = f"sqlite+aiosqlite:///{(BACKEND_DIR / 'tiktok.db').as_posix()}"
    fernet_key: str = ""
    admin_token: str = ""
    cors_origins: str = "http://localhost:5173"

    # --- Jobs ---
    enable_scheduler: bool = True
    order_sync_interval_seconds: int = 10
    analytics_sync_interval_seconds: int = 3600
    token_refresh_interval_seconds: int = 21600
    analytics_freeze_after_days: int = 15
    backfill_days: int = 30
    sync_overlap_seconds: int = 60

    # --- GMV definition (see docs/06-gmv-definition.md) ---
    gmv_amount_field: Literal["total_amount", "sub_total", "original_total_product_price"] = "total_amount"
    gmv_time_basis: Literal["paid", "create"] = "paid"
    gmv_include_cancelled: bool = True


settings = Settings()
