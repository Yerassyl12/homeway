import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.geo.schemas import Point

Trips = Annotated[int, Field(ge=1, le=99)]  # предел ставит админ, 99 — защита от опечатки


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AssignmentIn(Input):
    venue_ids: list[uuid.UUID] = Field(max_length=200)
    daily_trips: Trips | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class AssignmentOut(BaseModel):
    driver_id: uuid.UUID
    assigned: bool
    venue_ids: list[uuid.UUID]
    daily_trips: int | None
    note: str | None


class TargetIn(Input):
    trips: Trips


class StopOut(BaseModel):
    item_id: uuid.UUID
    full_name: str
    phone: str | None  # водителю — только во время рейса (trip-execution)
    point: Point
    note: str | None
    eta: datetime


class TripOut(BaseModel):
    id: uuid.UUID
    label: str
    venue_id: uuid.UUID
    venue_name: str
    pickup: Point
    pickup_note: str | None
    driver_id: uuid.UUID | None
    arrive_at: datetime
    ready_at: datetime
    end_at: datetime
    distance_m: int
    stops: list[StopOut]


class VenueTrips(BaseModel):
    venue_id: uuid.UUID
    venue_name: str
    trips: int


class PlanDriverOut(BaseModel):
    driver_id: uuid.UUID
    full_name: str
    phone: str
    promised: int | None
    target: int | None
    trips_count: int
    venues: list[VenueTrips]  # предварительный план
    trips: list[TripOut]  # окончательный план


class PlanOut(BaseModel):
    id: uuid.UUID
    shift_date: date
    kind: str
    status: str
    version: int
    built_at: datetime
    published_at: datetime | None
    outdated: bool
    warnings: list[str]
    drivers: list[PlanDriverOut]
    uncovered: list[TripOut]


class PublishIn(Input):
    force: bool = False


class RecommendationOut(BaseModel):
    id: uuid.UUID
    title: str
    effects: list[str]
    uncovered: int


class MyShiftOut(BaseModel):
    """Смена водителя: до публикации — только число рейсов, после — рейсы с адресами."""

    shift_date: date
    trips_count: int | None
    published: bool
    version: int | None
    trips: list[TripOut]
