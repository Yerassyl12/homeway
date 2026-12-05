import uuid
from datetime import date, datetime

from pydantic import BaseModel


class ArchivePerson(BaseModel):
    item_id: uuid.UUID
    full_name: str
    came: bool | None  # None — не отмечен
    dropped_at: datetime | None = None
    drop_source: str | None = None  # gps | driver | admin | unconfirmed


class ArchiveTrip(BaseModel):
    shift_date: date
    run_id: uuid.UUID
    label: str
    venue_id: uuid.UUID
    venue_name: str
    driver_id: uuid.UUID | None
    driver_name: str | None
    car: str | None  # «Toyota Camry, белый, 777 HWY 02» — какая машина у водителя сейчас
    meeting_at: datetime
    planned_end_at: datetime | None
    distance_m: int | None  # по плану
    track_m: int | None  # по треку GPS (от «Еду на точку» до конца рейса)
    step: str | None  # None — не отмечен водителем
    heading_at: datetime | None
    arrived_at: datetime | None
    departed_at: datetime | None
    finished_at: datetime | None
    by_admin: bool
    people: list[ArchivePerson]


class Totals(BaseModel):
    trips: int
    done: int
    cancelled: int
    not_marked: int
    people_planned: int
    people_came: int
    distance_km: float


class DriverTotals(Totals):
    driver_id: uuid.UUID
    full_name: str


class VenueTotals(Totals):
    venue_id: uuid.UUID
    name: str


class Summary(BaseModel):
    total: Totals
    drivers: list[DriverTotals]
    venues: list[VenueTotals]
