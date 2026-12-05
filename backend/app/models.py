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
from app.dispatch.models import (
    DriverAssignment,
    Plan,
    PlanDraft,
    PlanDriverCount,
    PlanTrip,
    PlanTripStop,
    Recommendation,
    ShiftDriverTarget,
)
from app.geo.models import Address
from app.identity.models import LoginAttempt, RefreshToken, User
from app.notify.models import Notified, PushToken
from app.routing.closures_models import RoadClosure
from app.shifts.models import DriverShiftAbsence, NightRequest, NightRequestItem
from app.trips.models import (
    CompanySettings,
    GpsPoint,
    PlanAck,
    TripEvent,
    TripLink,
    TripRun,
    TripRunPerson,
)

__all__ = [
    "Address",
    "AuditEvent",
    "Base",
    "CompanySettings",
    "DriverAssignment",
    "DriverPreferredVenue",
    "DriverProfile",
    "DriverShiftAbsence",
    "Employee",
    "GpsPoint",
    "LoginAttempt",
    "NightRequest",
    "NightRequestItem",
    "Notified",
    "Plan",
    "PlanAck",
    "PlanDraft",
    "PlanDriverCount",
    "PlanTrip",
    "PlanTripStop",
    "PushToken",
    "Recommendation",
    "RefreshToken",
    "RoadClosure",
    "ShiftDriverTarget",
    "TripEvent",
    "TripLink",
    "TripRun",
    "TripRunPerson",
    "User",
    "Vehicle",
    "Venue",
    "VenueAdmin",
]
