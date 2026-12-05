import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.geo.schemas import Point

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Step = Literal["heading", "waiting", "driving", "done", "cancelled"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EventIn(Input):
    id: uuid.UUID
    run_id: uuid.UUID
    kind: Literal["head", "arrive", "depart", "nobody", "finish", "stop"]
    at: AwareDatetime  # время на часах телефона
    came: list[uuid.UUID] = Field(default_factory=list, max_length=20)  # depart: кто вышел
    reason: Reason | None = None  # stop


class EventsIn(Input):
    sent_at: AwareDatetime  # часы телефона в момент отправки: по ним видно, врут ли они
    events: list[EventIn] = Field(min_length=1, max_length=50)


class EventOut(BaseModel):
    id: uuid.UUID
    accepted: bool
    code: str | None = None
    message: str | None = None


class AckIn(Input):
    shift_date: date
    plan_id: uuid.UUID


class MyStopOut(BaseModel):
    item_id: uuid.UUID
    full_name: str
    phone: str | None  # только пока идёт этот рейс
    point: Point
    note: str | None
    eta: datetime
    came: bool | None
    dropped_at: datetime | None = None
    drop_source: str | None = None  # gps | driver | admin | unconfirmed («не подтверждено GPS»)


class MyTripOut(BaseModel):
    run_id: uuid.UUID
    label: str
    venue_name: str
    pickup: Point
    pickup_note: str | None
    arrive_at: datetime
    meeting_at: datetime
    wait_until: datetime
    end_at: datetime
    step: Step | None
    has_photo: bool
    by_admin: bool
    stopped: bool
    stops: list[MyStopOut]


class MyShiftOut(BaseModel):
    """Смена водителя: до публикации — только число рейсов, после — рейсы с адресами."""

    shift_date: date
    trips_count: int | None
    published: bool
    version: int | None
    plan_id: uuid.UUID | None
    needs_ack: bool
    changes: list[str]
    trips: list[MyTripOut]


class StepIn(Input):
    """Шаг ставит админ компании: любой, без таймера и фото."""

    action: Literal["head", "arrive", "depart", "nobody", "finish", "back"]
    came: list[uuid.UUID] | None = Field(default=None, max_length=20)  # null — не менять отметки


class LivePersonOut(BaseModel):
    item_id: uuid.UUID
    came: bool | None
    dropped_at: datetime | None = None
    drop_source: str | None = None  # gps | driver | admin | unconfirmed («не подтверждено GPS»)


class LiveRunOut(BaseModel):
    driver_id: uuid.UUID | None
    trip_id: uuid.UUID
    run_id: uuid.UUID
    label: str = ""
    arrive_at: datetime | None = None  # быть на точке (по плану)
    step: Step | None
    heading_at: datetime | None
    arrived_at: datetime | None
    departed_at: datetime | None
    finished_at: datetime | None
    has_photo: bool
    by_admin: bool
    people: list[LivePersonOut]


class AlertOut(BaseModel):
    kind: Literal["stopped", "late", "gps"]
    run_id: uuid.UUID
    text: str


class LiveOut(BaseModel):
    runs: list[LiveRunOut]
    alerts: list[AlertOut]
    not_seen: list[str]  # водители, которые не подтвердили текущий план


class ContactIn(Input):
    phone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


class ContactOut(BaseModel):
    phone: str
    placeholder: bool  # номер ещё не указан: звонить по нему нельзя


class PublicTripOut(BaseModel):
    """Страница по ссылке. Ни адресов, ни телефонов сотрудников."""

    status: Literal["planned", "heading", "waiting", "driving", "done", "cancelled", "removed"]
    venue_name: str | None = None
    pickup_note: str | None = None
    meeting_at: datetime | None = None
    arrive_at: datetime | None = None
    people: list[str] = Field(default_factory=list)
    driver_name: str | None = None
    driver_phone: str | None = None
    plate: str | None = None
    car: str | None = None
    color: str | None = None
    has_car_photo: bool = False
    has_photo: bool = False
    # Где машина (пока водитель едет к вам или ждёт). Нет свежего GPS — пусто.
    car_lat: float | None = None
    car_lon: float | None = None
    car_seen_s: int | None = None
    eta_min: int | None = None  # «приедет через», пока едет к точке


class VenueTripOut(BaseModel):
    trip_id: uuid.UUID
    label: str
    meeting_at: datetime
    step: Step | None
    driver_name: str | None
    car: str | None
    people: list[str]
    url: str
    # Где машина, пока рейс идёт (решение: админ заведения видит машины своих рейсов).
    car_lat: float | None = None
    car_lon: float | None = None


class LinkOut(BaseModel):
    url: str


class GpsPointIn(Input):
    at: AwareDatetime
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=100_000)
    speed_ms: float | None = Field(default=None, ge=0, le=100)


class GpsIn(Input):
    sent_at: AwareDatetime
    points: list[GpsPointIn] = Field(min_length=1, max_length=500)


class GpsOut(BaseModel):
    received: int
    kept: int  # остальные — вне смены, вне Алматы или слишком неточные


class PositionOut(BaseModel):
    driver_id: uuid.UUID
    full_name: str
    lat: float
    lon: float
    at: datetime
    age_s: int
    on_shift: bool
