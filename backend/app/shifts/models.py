"""Заявки заведений на смену, люди в заявке, водители «не работает в смену»."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class NightRequest(Base):
    """Заявка заведения на смену (одна на заведение и дату)."""

    __tablename__ = "night_requests"
    __table_args__ = (
        UniqueConstraint("venue_id", "shift_date", name="uq_night_requests_venue_date"),
        CheckConstraint(
            "expected_people IS NULL OR expected_people BETWEEN 1 AND 200",
            name="expected_people_range",
        ),
        Index("ix_night_requests_shift_date", "shift_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"))
    shift_date: Mapped[date] = mapped_column(Date)
    needed: Mapped[bool | None]  # None — ещё не ответили
    expected_people: Mapped[int | None] = mapped_column(SmallInteger)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    answered_late: Mapped[bool] = mapped_column(server_default=text("false"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class NightRequestItem(Base):
    """Человек в заявке. Снятых не удаляем (cancelled_at) — для журнала и архива."""

    __tablename__ = "night_request_items"
    __table_args__ = (
        # Один человек — один раз в заявке (среди не снятых).
        Index(
            "uq_night_request_items_active",
            "request_id",
            "employee_id",
            unique=True,
            postgresql_where=text("cancelled_at IS NULL"),
        ),
        CheckConstraint(
            "(override_lat IS NULL) = (override_lon IS NULL)", name="override_both_or_none"
        ),
        CheckConstraint(
            "override_source IS NULL OR override_source IN ('2gis_link', 'coordinates', 'map_pin')",
            name="override_source_allowed",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("night_requests.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    exit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # «Другой адрес на сегодня»: карточка сотрудника не меняется.
    override_lat: Mapped[float | None] = mapped_column(Float)
    override_lon: Mapped[float | None] = mapped_column(Float)
    override_note: Mapped[str | None] = mapped_column(String(500))
    override_source: Mapped[str | None] = mapped_column(String(16))
    override_link: Mapped[str | None] = mapped_column(String(1000))
    added_late: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class DriverShiftAbsence(Base):
    """Водитель не работает в эту смену (отмечает админ компании)."""

    __tablename__ = "driver_shift_absences"

    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    shift_date: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    reason: Mapped[str] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
