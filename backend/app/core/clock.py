"""Единая точка получения текущего времени (UTC).

Весь код берёт время через `clock.utcnow()`, чтобы тесты могли «перематывать» время.
"""

from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)
