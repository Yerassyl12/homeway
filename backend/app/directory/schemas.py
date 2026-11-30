import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.directory.models import VenueKind
from app.geo.schemas import LocationSource, Point

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Link = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListOut[T](BaseModel):
    items: list[T]
    total: int


# --- Заведения --------------------------------------------------------------------------


class VenueIn(Input):
    name: Name
    kind: VenueKind
    address_text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    pickup: Point
    pickup_note: Note | None = None


class VenueUpdateIn(Input):
    name: Name | None = None
    kind: VenueKind | None = None
    address_text: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
        | None
    ) = None
    pickup: Point | None = None
    pickup_note: Note | None = None


class VenueAdminsIn(Input):
    user_ids: list[uuid.UUID] = Field(max_length=20)


class PersonOut(BaseModel):
    id: uuid.UUID
    full_name: str
    phone: str


class VenueOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: VenueKind
    address_text: str
    pickup: Point
    pickup_note: str | None
    is_active: bool
    admins: list[PersonOut]
    employees_count: int
    created_at: datetime
    updated_at: datetime


class VenueBriefOut(BaseModel):
    id: uuid.UUID
    name: str


# --- Сотрудники -------------------------------------------------------------------------


class Location(Input):
    """Точка дома: координаты + откуда они взялись."""

    point: Point
    source: LocationSource
    link: Link | None = None


class EmployeeIn(Input):
    full_name: Name
    phone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    position: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    home: Location
    home_note: Note | None = None


class EmployeeUpdateIn(Input):
    full_name: Name | None = None
    phone: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)] | None
    ) = None
    position: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    home: Location | None = None
    home_note: Note | None = None


class EmployeeOut(BaseModel):
    id: uuid.UUID
    venue_id: uuid.UUID
    venue_name: str
    full_name: str
    phone: str
    position: str | None
    home: Point
    home_note: str | None
    location_source: LocationSource
    source_link: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ImportRowIn(Input):
    venue_id: uuid.UUID
    employee: EmployeeIn


class ImportIn(Input):
    rows: list[ImportRowIn] = Field(min_length=1, max_length=1000)


class ImportRowOut(BaseModel):
    row: int  # номер строки в Excel
    venue_name: str
    full_name: str
    phone: str
    venue_id: uuid.UUID | None
    employee: EmployeeIn | None  # null — строку загрузить нельзя, причина в errors
    errors: list[str]
    warnings: list[str]


class ImportPreviewOut(BaseModel):
    rows: list[ImportRowOut]
    ready: int


class ImportResultOut(BaseModel):
    created: int


# --- Водители ---------------------------------------------------------------------------


class DriverProfileIn(Input):
    home: Location | None = None
    home_note: Note | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    preferred_venue_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)


class VehicleIn(Input):
    plate: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    make_model: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    color: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    seats: int = Field(description="4 или 6")


class VehicleOut(BaseModel):
    id: uuid.UUID
    plate: str
    plate_display: str
    make_model: str
    color: str
    seats: int
    has_photo: bool
    updated_at: datetime


class DriverOut(BaseModel):
    id: uuid.UUID
    full_name: str
    phone: str
    is_active: bool
    home: Point | None
    home_note: str | None
    location_source: LocationSource | None
    source_link: str | None
    notes: str | None
    preferred_venues: list[VenueBriefOut]
    vehicle: VehicleOut | None
    # Хватает ли данных для расчёта: есть дом и машина.
    complete: bool
