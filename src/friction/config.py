from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    google_places_api_key: SecretStr | None = Field(default=None, alias="GOOGLE_PLACES_API_KEY")
    db_path: str = Field(default="friction.db", alias="FRICTION_DB")
    min_interval: float = Field(default=1.0, alias="FRICTION_MIN_INTERVAL")


def get_settings() -> Settings:
    return Settings()
