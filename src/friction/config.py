from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    google_places_api_key: SecretStr | None = Field(default=None, alias="GOOGLE_PLACES_API_KEY")
    db_path: str = Field(default="friction.db", alias="FRICTION_DB")
    min_interval: float = Field(default=1.0, alias="FRICTION_MIN_INTERVAL")
    pagespeed_api_key: SecretStr | None = Field(default=None, alias="PAGESPEED_API_KEY")
    audit_stale_days: int = Field(default=7, alias="FRICTION_AUDIT_STALE_DAYS")
    dom_timeout: float = Field(default=20.0, alias="FRICTION_DOM_TIMEOUT")
    dom_stale_days: int = Field(default=7, alias="FRICTION_DOM_STALE_DAYS")
    screenshot_dir: str = Field(default="screenshots", alias="FRICTION_SCREENSHOT_DIR")
    export_dir: str = Field(default="exports", alias="FRICTION_EXPORT_DIR")


def get_settings() -> Settings:
    return Settings()
