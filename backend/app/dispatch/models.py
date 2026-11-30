"""План смены: закрепления водителей, версии плана, рейсы и остановки."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class DriverAssignment(Base):
    """Постоянное закрепление. Пока оно есть, закреплённые заведения водителя — жёсткие."""

    __tablename__ = "driver_assignments"
    __table_args__ = (
        CheckConstraint("daily_trips IS NULL OR daily_trips >= 1", name="trips_range"),
    )

    driver_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("driver_profiles.user_id"), primary_key=True
    )
    daily_trips: Mapped[int | None] = mapped_column(SmallInteger)
    note: Mapped[str | None] = mapped_column(String(300))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ShiftDriverTarget(Base):
    """Число рейсов водителя на одну смену (важнее постоянного закрепления)."""

    __tablename__ = "shift_driver_targets"
    __table_args__ = (CheckConstraint("trips >= 1", name="trips_range"),)

    shift_date: Mapped[date] = mapped_column(Date, primary_key=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    trips: Mapped[int] = mapped_column(SmallInteger)


class Plan(Base):
    __tablename__ = "plans"
    __table_args__ = (
        CheckConstraint("kind IN ('preliminary', 'final')", name="kind_allowed"),
        CheckConstraint("status IN ('draft', 'published')", name="status_allowed"),
        Index("ix_plans_shift", "shift_date", "kind", "built_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shift_date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)
    # Отпечаток заявок и водителей, по которым построен план: изменились — план устарел.
    fingerprint: Mapped[str] = mapped_column(String(64))
    warnings: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class PlanDriverCount(Base):
    """Предварительный план: водитель → заведение → рейсов (обещание в 18:00)."""

    __tablename__ = "plan_driver_counts"

    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"), primary_key=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"), primary_key=True)
    trips: Mapped[int] = mapped_column(SmallInteger)


class PlanTrip(Base):
    __tablename__ = "plan_trips"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"), index=True)
    # Постоянный номер рейса: один во всех версиях плана, к нему привязаны шаги и фото.
    run_id: Mapped[uuid.UUID] = mapped_column(index=True, default=uuid.uuid4)
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    seq: Mapped[int] = mapped_column(SmallInteger)  # номер рейса у водителя
    label: Mapped[str] = mapped_column(String(220))
    arrive_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ready_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    distance_m: Mapped[int] = mapped_column(Integer)
    # Решил админ: рекомендации не отбирают рейс и не меняют его состав без причины.
    manual: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    # Время на точке задал админ (иначе — за 5 минут до времени сбора).
    fixed_arrive: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)


class PlanTripStop(Base):
    __tablename__ = "plan_trip_stops"

    trip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_trips.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("night_request_items.id"), index=True)
    eta: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # По каким данным построено: изменились — рейс пересчитывается.
    exit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)


class PlanDraft(Base):
    """Неопубликованные ручные правки. Одна смена — один черновик."""

    __tablename__ = "plan_drafts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shift_date: Mapped[date] = mapped_column(Date, unique=True)
    base_plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    revision: Mapped[int] = mapped_column(Integer)
    trips: Mapped[dict[str, Any]] = mapped_column(JSONB)
    history: Mapped[list[Any]] = mapped_column(JSONB)  # действия: название и как отменить
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Recommendation(Base):
    """Вариант исправления опубликованного плана. Живёт, пока заявки снова не изменились."""

    __tablename__ = "recommendations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    seq: Mapped[int] = mapped_column(SmallInteger)
    title: Mapped[str] = mapped_column(String(100))
    effects: Mapped[list[Any]] = mapped_column(JSONB)
    trips: Mapped[list[Any]] = mapped_column(JSONB)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
