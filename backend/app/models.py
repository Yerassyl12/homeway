"""Реестр моделей для Alembic: импортируйте сюда модели каждого нового модуля."""

from app.audit.models import AuditEvent
from app.core.db import Base
from app.directory.models import (
    DriverPreferredVenue,
    DriverProfile,
    Employee,
    Vehicle,
    Venue,
    VenueAdmin,
)
from app.identity.models import LoginAttempt, RefreshToken, User
from app.routing.closures_models import RoadClosure
from app.shifts.models import DriverShiftAbsence, NightRequest, NightRequestItem

__all__ = [
    "AuditEvent",
    "Base",
    "DriverPreferredVenue",
    "DriverProfile",
    "DriverShiftAbsence",
    "Employee",
    "LoginAttempt",
    "NightRequest",
    "NightRequestItem",
    "RefreshToken",
    "RoadClosure",
    "User",
    "Vehicle",
    "Venue",
    "VenueAdmin",
]
