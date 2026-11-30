import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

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
    can_rebuild: bool = True  # первый рейс ещё не начался
    edits: int = 0  # неопубликованных ручных правок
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


# --- Ручная правка --------------------------------------------------------------------------------

TripKey = Annotated[str, StringConstraints(min_length=1, max_length=36)]


class ChangeIn(Input):
    """Одно действие админа.

    assign: trip_id, driver_id (null — снять) · swap: trip_id, other_id · delete: trip_id
    move: item_id, other_id (null — в «Без рейса») · order: trip_id, item_ids
    add: venue_id, item_ids, driver_id, arrive_at (null — за 5 минут до первого выхода)
    """

    revision: int
    kind: Literal["assign", "swap", "move", "order", "add", "delete"]
    trip_id: TripKey | None = None
    other_id: TripKey | None = None
    driver_id: uuid.UUID | None = None
    item_id: uuid.UUID | None = None
    item_ids: list[uuid.UUID] = Field(default_factory=list, max_length=6)
    venue_id: uuid.UUID | None = None
    arrive_at: AwareDatetime | None = None


class UndoIn(Input):
    revision: int


class DraftPublishIn(Input):
    revision: int
    confirmed: list[Annotated[str, StringConstraints(max_length=1000)]] = Field(max_length=2000)


class DraftPersonOut(BaseModel):
    item_id: uuid.UUID
    full_name: str
    exit_at: datetime
    venue_id: uuid.UUID


class DraftStopOut(BaseModel):
    item_id: uuid.UUID
    full_name: str
    exit_at: datetime
    eta: datetime


class DraftTripOut(BaseModel):
    id: str
    label: str
    venue_id: uuid.UUID
    venue_name: str
    driver_id: uuid.UUID | None
    arrive_at: datetime
    ready_at: datetime
    end_at: datetime
    distance_m: int
    state: Literal["planned", "started", "finished"]
    edited: bool
    stops: list[DraftStopOut]


class DraftDriverOut(BaseModel):
    driver_id: uuid.UUID
    full_name: str
    seats: int | None
    working: bool
    trips_count: int


class DraftVenueOut(BaseModel):
    venue_id: uuid.UUID
    name: str


class DraftWarningOut(BaseModel):
    text: str
    trip_ids: list[str]
    new: bool  # появилось из-за правок: перед публикацией надо подтвердить


class DraftOut(BaseModel):
    id: uuid.UUID
    shift_date: date
    revision: int
    base_version: int
    base_published: bool
    updated_by: str
    updated_at: datetime
    undo: str | None
    trips: list[DraftTripOut]
    drivers: list[DraftDriverOut]
    venues: list[DraftVenueOut]
    loose: list[DraftPersonOut]
    changes: list[str]
    warnings: list[DraftWarningOut]


class CandidateOut(BaseModel):
    driver_id: uuid.UUID
    full_name: str
    trips_count: int
    drive_s: int | None
    reasons: list[str]  # пусто — подходит
    possible: bool
