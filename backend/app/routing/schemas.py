import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.geo.schemas import Point
from app.routing.closures_models import RADIUS_MAX_M, RADIUS_MIN_M


class ClosureIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    center: Point
    radius_m: int = Field(default=50, ge=RADIUS_MIN_M, le=RADIUS_MAX_M)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    # «До утра» (до 08:00 по Алматы) | «до даты» (ends_at) | «пока не сниму».
    until: Literal["morning", "date", "forever"] = "morning"
    ends_at: datetime | None = None


class ClosureOut(BaseModel):
    id: uuid.UUID
    center: Point
    radius_m: int
    reason: str
    source: str
    starts_at: datetime
    ends_at: datetime | None
    ended_at: datetime | None
    active: bool
    created_by_name: str | None


class RouteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    points: list[Point] = Field(min_length=2, max_length=10)


class LegOut(BaseModel):
    duration_s: int
    distance_m: int


class RouteOut(BaseModel):
    duration_s: int
    distance_m: int
    legs: list[LegOut]
    geometry: str  # polyline6
    closures_considered: int


class StatusOut(BaseModel):
    available: bool
    version: str | None = None
    map_date: str | None = None
    active_closures: int
