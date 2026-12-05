from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, model_validator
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
    # Адрес сайта, из которого собираются ссылки персоналу: <public_url>/t/<токен>.
    public_url: str = "http://localhost:5173"
    # Последняя версия приложения Android: номер сборки и ссылка на APK. 0 — не проверять.
    android_version_code: int = 0
    android_apk_url: str = ""
    # Ключ Firebase для уведомлений (вне git). Нет файла — уведомления выключены.
    firebase_key_file: str = "../local/firebase/service-account.json"
    # Выпуски обновлений приложения по воздуху (вне git).
    updates_dir: str = "../local/updates"

    # Сервер маршрутов Valhalla (infra/docker-compose.yml, сервис routing).
    routing_url: str = "http://localhost:8002"
    # Поправка времени в пути. 1.1 — по сравнению с 2GIS ночью (MEGA → Dostyk Plaza: 2GIS 13 мин,
    # Valhalla без дневной таблицы скоростей 11,4 мин). Уточним по GPS-трекам из архива.
    routing_duration_factor: float = 1.1
    routing_timeout_s: float = 60.0

    dispatch_autorun: bool = True  # планы в 18:00 и 21:00 строятся сами
    dispatch_solver_seconds: int = 20  # сколько OR-Tools улучшает план

    # Смена (время Алматы, «ЧЧ:ММ»). Смена — календарная дата; время до полудня — следующий день.
    shift_answer_deadline: str = "18:00"  # «нужна ли развозка, ~сколько человек»
    shift_list_deadline: str = "21:00"  # точный список: кто и во сколько
    shift_window_start: str = "18:00"  # время выхода — не раньше
    shift_window_end: str = "08:00"  # … и не позже (следующего утра)
    shift_quick_times: str = (
        "22:00,22:30,23:00,23:30,00:00,00:30,01:00,01:30,02:00,02:30,03:00,03:30,04:00"
    )

    @model_validator(mode="after")
    def no_dev_secrets_in_production(self) -> Self:
        if self.environment == "production":
            if len(self.jwt_secret) < 32 or "change-me" in self.jwt_secret:
                raise ValueError(
                    "JWT_SECRET: в production нужна своя случайная строка от 32 знаков"
                )
            if "homeway_dev_password" in self.database_url:
                raise ValueError("DATABASE_URL: в production нельзя учебный пароль базы")
        return self

    @property
    def cookies_secure(self) -> bool:
        # В разработке веб-панель открывается по http://localhost.
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
