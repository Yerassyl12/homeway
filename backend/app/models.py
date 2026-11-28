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

__all__ = [
    "AuditEvent",
    "Base",
    "DriverPreferredVenue",
    "DriverProfile",
    "Employee",
    "LoginAttempt",
    "RefreshToken",
    "RoadClosure",
    "User",
    "Vehicle",
    "Venue",
    "VenueAdmin",
]
