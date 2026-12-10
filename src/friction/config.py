from typing import Literal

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

    # Phase 6: manual outreach sending (constitution v1.1.0, Principle IV)
    smtp_host: str | None = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, ge=1, le=65535, alias="SMTP_PORT")
    smtp_security: Literal["starttls", "ssl", "none"] = Field(default="starttls",
                                                             alias="SMTP_SECURITY")
    smtp_user: str | None = Field(default=None, alias="SMTP_USER")
    smtp_password: SecretStr | None = Field(default=None, alias="SMTP_PASSWORD")
    smtp_from: str | None = Field(default=None, alias="SMTP_FROM")
    smtp_from_name: str | None = Field(default=None, alias="SMTP_FROM_NAME")
    smtp_postal_address: str | None = Field(default=None, alias="SMTP_POSTAL_ADDRESS")
    send_daily_cap: int = Field(default=20, ge=0, alias="FRICTION_SEND_DAILY_CAP")  # 0 = no cap

    # Phase 9: inbox intake (read-only IMAP; constitution v1.1.1)
    imap_host: str | None = Field(default=None, alias="IMAP_HOST")
    imap_port: int = Field(default=993, ge=1, le=65535, alias="IMAP_PORT")
    imap_security: Literal["ssl", "starttls"] = Field(default="ssl", alias="IMAP_SECURITY")
    imap_user: str | None = Field(default=None, alias="IMAP_USER")
    imap_password: SecretStr | None = Field(default=None, alias="IMAP_PASSWORD")
    imap_folder: str = Field(default="INBOX", alias="IMAP_FOLDER")

    # Phase 10: follow-ups (constitution v1.2.0)
    follow_up_days: int = Field(default=5, ge=1, alias="FRICTION_FOLLOW_UP_DAYS")
    max_follow_ups: int = Field(default=1, ge=0, alias="FRICTION_MAX_FOLLOW_UPS")  # 0 = off


def get_settings() -> Settings:
    return Settings()
