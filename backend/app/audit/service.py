from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.core import clock
from app.identity.models import User

# Ключи, которые никогда не попадают в журнал (сравнение по вхождению, без учёта регистра).
SECRET_KEY_PARTS = ("password", "token", "hash", "secret")


def sanitize(value: Any) -> Any:
    """Рекурсивно убирает из payload всё, что похоже на секрет."""
    if isinstance(value, dict):
        return {
            k: sanitize(v)
            for k, v in value.items()
            if not any(part in str(k).lower() for part in SECRET_KEY_PARTS)
        }
    if isinstance(value, list | tuple):
        return [sanitize(v) for v in value]
    return value


async def record_event(
    db: AsyncSession,
    *,
    actor: User | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    payload: dict[str, Any] | None = None,
    ip: str | None = None,
) -> AuditEvent:
    """Записывает событие в текущую транзакцию: откатится вместе с действием."""
    event = AuditEvent(
        occurred_at=clock.utcnow(),
        actor_user_id=actor.id if actor else None,
        actor_role=actor.role if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        payload=sanitize(payload or {}),
        ip=ip,
    )
    db.add(event)
    await db.flush()
    return event
