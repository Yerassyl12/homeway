"""Перекрытия дорог. Круг (area) строит сама база из центра и радиуса — GENERATED STORED."""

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
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

RADIUS_MIN_M = 20
RADIUS_MAX_M = 300


class ClosureSource(StrEnum):
    COMPANY_ADMIN = "company_admin"
    DRIVER = "driver"  # кнопка «Дорога перекрыта» — модуль trip-execution


class RoadClosure(Base):
    __tablename__ = "road_closures"
    __table_args__ = (
        CheckConstraint(
            f"radius_m BETWEEN {RADIUS_MIN_M} AND {RADIUS_MAX_M}", name="radius_allowed"
        ),
        CheckConstraint("source IN ('company_admin', 'driver')", name="source_allowed"),
        CheckConstraint("ends_at IS NULL OR ends_at > starts_at", name="ends_after_start"),
        Index("ix_road_closures_area", "area", postgresql_using="gist"),
        Index("ix_road_closures_ends_at_ended_at", "ends_at", "ended_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    center_lat: Mapped[float] = mapped_column(Float)
    center_lon: Mapped[float] = mapped_column(Float)
    radius_m: Mapped[int] = mapped_column(SmallInteger)
    # 16 сегментов на круг: точности хватает, а Valhalla получает короткий многоугольник.
    area: Mapped[object] = mapped_column(
        Geography(geometry_type="POLYGON", srid=4326, spatial_index=False),
        Computed(
            "ST_Buffer(ST_SetSRID(ST_MakePoint(center_lon, center_lat), 4326)::geography, "
            "radius_m, 'quad_segs=4')::geography",
            persisted=True,
        ),
    )
    reason: Mapped[str] = mapped_column(String(200))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(16))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
