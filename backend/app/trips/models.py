"""Ход рейса. `TripRun.id` — постоянный номер: он же `plan_trips.run_id` в каждой версии плана."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

TS = DateTime(timezone=True)


class TripRun(Base):
    __tablename__ = "trip_runs"
    __table_args__ = (
        CheckConstraint(
            "step IS NULL OR step IN ('heading', 'waiting', 'driving', 'done', 'cancelled')",
            name="step_allowed",
        ),
        # Фото старше 90 дней удаляются: находим их быстро.
        Index("ix_trip_runs_photo", "shift_date", postgresql_where=text("photo_key IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    shift_date: Mapped[date] = mapped_column(Date, index=True)
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    # Снимок рейса: план может измениться, а история — нет.
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"))
    label: Mapped[str] = mapped_column(String(220))
    meeting_at: Mapped[datetime] = mapped_column(TS)
    step: Mapped[str | None] = mapped_column(String(16))
    heading_at: Mapped[datetime | None] = mapped_column(TS)
    arrived_at: Mapped[datetime | None] = mapped_column(TS)
    departed_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    photo_key: Mapped[str | None] = mapped_column(String(64))
    by_admin: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    # Кого снял с заявки «Никто не вышел»: админ может вернуть шаг назад.
    cancelled_items: Mapped[list[Any]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"), default=list
    )
    stopped_at: Mapped[datetime | None] = mapped_column(TS)  # «Не могу продолжать»
    stop_reason: Mapped[str | None] = mapped_column(String(300))
    # Км по треку GPS: от «Еду на точку» до конца рейса. Считается, когда рейс закончен.
    track_m: Mapped[int | None] = mapped_column(Integer)


class TripLink(Base):
    """Ссылка персоналу. Токен случайный (256 бит), его не угадать перебором."""

    __tablename__ = "trip_links"

    run_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(43), unique=True)
    shift_date: Mapped[date] = mapped_column(Date)


class TripRunPerson(Base):
    """Вышел человек или нет. Строки нет — «не отмечен»."""

    __tablename__ = "trip_run_people"
    __table_args__ = (
        CheckConstraint(
            "drop_source IS NULL OR drop_source IN ('gps', 'driver', 'admin', 'unconfirmed')",
            name="drop_source_allowed",
        ),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trip_runs.id"), primary_key=True)
    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("night_request_items.id"), primary_key=True
    )
    came: Mapped[bool] = mapped_column(Boolean)
    # Высажен: когда и кто заметил. «unconfirmed» — рейс закрылся, а GPS высадку не увидел.
    dropped_at: Mapped[datetime | None] = mapped_column(TS)
    drop_source: Mapped[str | None] = mapped_column(String(12))


class TripEvent(Base):
    """Нажатие в телефоне. id придумывает телефон: повторная отправка не создаёт дубль."""

    __tablename__ = "trip_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(16))
    phone_at: Mapped[datetime] = mapped_column(TS)
    at: Mapped[datetime] = mapped_column(TS)  # с поправкой на неверные часы телефона
    received_at: Mapped[datetime] = mapped_column(TS)
    error: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str | None] = mapped_column(String(300))


class PlanAck(Base):
    """Версия плана, которую водитель видел и подтвердил."""

    __tablename__ = "plan_acks"

    shift_date: Mapped[date] = mapped_column(Date, primary_key=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    acked_at: Mapped[datetime] = mapped_column(TS)


class CompanySettings(Base):
    __tablename__ = "company_settings"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    contact_phone: Mapped[str] = mapped_column(String(20))


class GpsPoint(Base):
    """Где была машина. Только во время смены водителя; через 90 дней удаляется."""

    __tablename__ = "gps_points"
    __table_args__ = (
        UniqueConstraint("driver_id", "at"),  # повторная отправка пачки не создаёт дублей
        Index("ix_gps_points_shift_date", "shift_date", "driver_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    shift_date: Mapped[date] = mapped_column(Date)
    at: Mapped[datetime] = mapped_column(TS)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    accuracy_m: Mapped[float | None] = mapped_column(Float)
    speed_ms: Mapped[float | None] = mapped_column(Float)
    received_at: Mapped[datetime] = mapped_column(TS)
