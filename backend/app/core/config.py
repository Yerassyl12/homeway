from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки из переменных окружения или файла .env (в backend/ или в корне репо)."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: str
    test_database_url: str | None = None
    jwt_secret: str = Field(min_length=16)
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30

    # Зона обслуживания: Алматы с пригородами. Точки вне неё отклоняются.
    service_area_min_lat: float = 43.05
    service_area_max_lat: float = 43.55
    service_area_min_lon: float = 76.55
    service_area_max_lon: float = 77.35

    # Хранилище загруженных файлов (фото машин и т.п.).
    uploads_dir: str = "var/uploads"

    # Сервер маршрутов Valhalla (infra/docker-compose.yml, сервис routing).
    routing_url: str = "http://localhost:8002"
    # Поправка времени в пути. 1.1 — по сравнению с 2GIS ночью (MEGA → Dostyk Plaza: 2GIS 13 мин,
    # Valhalla без дневной таблицы скоростей 11,4 мин). Уточним по GPS-трекам из архива.
    routing_duration_factor: float = 1.1
    routing_timeout_s: float = 60.0

    @property
    def cookies_secure(self) -> bool:
        # В разработке веб-панель открывается по http://localhost.
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
