import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.directory.schemas import Location
from app.geo.schemas import Point
from app.shifts.rules import AnswerState

Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
HHMM = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{1,2}:\d{2}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnswerIn(Input):
    needed: bool
    expected_people: int | None = Field(default=None, ge=1, le=200)


class ItemIn(Input):
    employee_id: uuid.UUID
    exit_time: HHMM
    override: Location | None = None  # «другой адрес на сегодня»
    override_note: Note | None = None


class ItemUpdateIn(Input):
    exit_time: HHMM | None = None
    override: Location | None = None  # null — вернуть домашний адрес
    override_note: Note | None = None


class ItemOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    full_name: str
    phone: str
    position: str | None
    exit_time: str  # «01:30» по Алматы
    exit_at: datetime
    point: Point  # куда везти: разовый адрес или дом
    home_note: str | None
    override: bool
    override_note: str | None
    added_late: bool


class ShiftOut(BaseModel):
    venue_id: uuid.UUID
    venue_name: str
    shift_date: date
    needed: bool | None
    expected_people: int | None
    cars_hint: int | None  # примерно машин (по 4 человека)
    answered_at: datetime | None
    answered_late: bool
    answer_state: AnswerState
    can_answer: bool
    can_add: bool
    can_change: bool
    answer_deadline: datetime
    list_deadline: datetime
    quick_times: list[str]
    items: list[ItemOut]


class VenueShiftSummary(BaseModel):
    venue_id: uuid.UUID
    venue_name: str
    answer: str  # on_time | late | none
    needed: bool | None
    expected_people: int | None
    selected: int
    late_changes: int
    answered_at: datetime | None


class ShiftSummaryOut(BaseModel):
    shift_date: date
    answer_deadline: datetime
    list_deadline: datetime
    venues: list[VenueShiftSummary]


class LateAnswerOut(BaseModel):
    venue_id: uuid.UUID
    venue_name: str
    needed: bool | None
    expected_people: int | None
    answered_at: datetime


class AbsenceIn(Input):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class DriverShiftOut(BaseModel):
    driver_id: uuid.UUID
    full_name: str
    phone: str
    complete: bool  # есть дом и машина
    absent: bool
    reason: str | None
    target: int | None  # рейсов на эту смену, если админ указал


class InputPerson(BaseModel):
    item_id: uuid.UUID
    employee_id: uuid.UUID
    full_name: str
    phone: str
    exit_at: datetime
    point: Point


class InputVenue(BaseModel):
    venue_id: uuid.UUID
    venue_name: str
    pickup: Point
    pickup_note: str | None
    people: list[InputPerson]


class InputDriver(BaseModel):
    driver_id: uuid.UUID
    full_name: str
    home: Point
    seats: int
    preferred_venue_ids: list[uuid.UUID]


class ShiftInputOut(BaseModel):
    """Всё, что нужно dispatch для плана смены."""

    shift_date: date
    venues: list[InputVenue]
    drivers: list[InputDriver]
