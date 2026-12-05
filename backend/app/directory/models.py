"""Справочники: заведения, их админы, сотрудники, профили водителей, машины.

Точки хранятся двумя числами lat/lon, а колонка geography(Point) вычисляется базой из них
(GENERATED ... STORED): код работает с обычными числами, PostGIS — с геометрией и индексами.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from geoalchemy2 import Geography
from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class VenueKind(StrEnum):
    RESTAURANT = "restaurant"
    MALL = "mall"
    OTHER = "other"


def _point_expr(lat: str, lon: str) -> Computed:
    return Computed(f"ST_SetSRID(ST_MakePoint({lon}, {lat}), 4326)::geography", persisted=True)


def _geography() -> Geography:
    # spatial_index=False: GiST-индексы создаются явно в миграции.
    return Geography(geometry_type="POINT", srid=4326, spatial_index=False)


class Venue(Base):
    __tablename__ = "venues"
    __table_args__ = (
        CheckConstraint("kind IN ('restaurant', 'mall', 'other')", name="kind_allowed"),
        Index("ix_venues_pickup_point", "pickup_point", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[VenueKind] = mapped_column(String(16))
    address_text: Mapped[str] = mapped_column(String(300))
    pickup_lat: Mapped[float] = mapped_column(Float)
    pickup_lon: Mapped[float] = mapped_column(Float)
    pickup_point: Mapped[object] = mapped_column(
        _geography(), _point_expr("pickup_lat", "pickup_lon")
    )
    pickup_note: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class VenueAdmin(Base):
    """Админ ↔ заведение, многие-ко-многим (решено в SPEC-identity)."""

    __tablename__ = "venue_admins"

    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


LOCATION_SOURCES = "location_source IN ('2gis_link', 'coordinates', 'map_pin', 'address')"


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint(LOCATION_SOURCES, name="location_source_allowed"),
        Index("ix_employees_venue_id_is_active", "venue_id", "is_active"),
        Index("ix_employees_home_point", "home_point", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"))
    full_name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(16))  # E.164
    position: Mapped[str | None] = mapped_column(String(100))
    home_lat: Mapped[float] = mapped_column(Float)
    home_lon: Mapped[float] = mapped_column(Float)
    home_point: Mapped[object] = mapped_column(_geography(), _point_expr("home_lat", "home_lon"))
    home_note: Mapped[str | None] = mapped_column(String(500))
    location_source: Mapped[str] = mapped_column(String(16))
    source_link: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DriverProfile(Base):
    """Данные водителя для расчёта. Лимита рейсов здесь нет: его указывают каждый вечер."""

    __tablename__ = "driver_profiles"
    __table_args__ = (
        CheckConstraint("(home_lat IS NULL) = (home_lon IS NULL)", name="home_both_or_none"),
        CheckConstraint(
            f"location_source IS NULL OR {LOCATION_SOURCES}", name="location_source_allowed"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    home_lat: Mapped[float | None] = mapped_column(Float)
    home_lon: Mapped[float | None] = mapped_column(Float)
    home_point: Mapped[object | None] = mapped_column(
        _geography(), _point_expr("home_lat", "home_lon")
    )
    home_note: Mapped[str | None] = mapped_column(String(500))
    location_source: Mapped[str | None] = mapped_column(String(16))
    source_link: Mapped[str | None] = mapped_column(String(1000))
    notes: Mapped[str | None] = mapped_column(String(1000))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DriverPreferredVenue(Base):
    __tablename__ = "driver_preferred_venues"

    driver_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("driver_profiles.user_id"), primary_key=True
    )
    venue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("venues.id"), primary_key=True, index=True
    )


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (CheckConstraint("seats IN (4, 6)", name="seats_allowed"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    # Одна текущая машина у водителя.
    driver_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("driver_profiles.user_id"), unique=True
    )
    plate: Mapped[str] = mapped_column(String(16), unique=True)  # нормализованный: 123ABC02
    make_model: Mapped[str] = mapped_column(String(100))
    color: Mapped[str] = mapped_column(String(50))
    seats: Mapped[int] = mapped_column(SmallInteger)
    photo_key: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
