"""Уведомления на телефон: кому, что и один раз."""

import asyncio
import logging
import uuid
from datetime import datetime
from pathlib import Path

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.identity.models import User
from app.notify.fcm import Fcm, Message, Sender
from app.notify.models import Notified, PushToken

log = logging.getLogger("homeway.notify")
BACKEND_DIR = Path(__file__).resolve().parents[2]

_sender: Sender | None = None
_tasks: set[asyncio.Task[None]] = set()


def sender() -> Sender | None:
    """Отправитель в Google. Нет ключа Firebase — None (уведомления выключены)."""
    global _sender
    if _sender is None:
        path = Path(get_settings().firebase_key_file)
        path = path if path.is_absolute() else BACKEND_DIR / path
        if path.exists():
            _sender = Fcm(path, httpx.AsyncClient(timeout=10))
    return _sender


def set_sender(value: Sender | None) -> None:
    """Для тестов: подменить отправителя."""
    global _sender
    _sender = value


async def save_token(db: AsyncSession, *, user: User, token: str, platform: str) -> None:
    await db.execute(
        insert(PushToken)
        .values(token=token, user_id=user.id, platform=platform, updated_at=clock.utcnow())
        .on_conflict_do_update(
            index_elements=["token"],
            set_={"user_id": user.id, "platform": platform, "updated_at": clock.utcnow()},
        )
    )
    await db.commit()


async def drop_token(db: AsyncSession, *, user: User, token: str) -> None:
    await db.execute(
        delete(PushToken).where(PushToken.token == token, PushToken.user_id == user.id)
    )
    await db.commit()


async def once(db: AsyncSession, key: str) -> bool:
    """Первый раз с этим ключом — True (и запоминает). Напоминание не придёт дважды."""
    result = await db.execute(
        insert(Notified).values(key=key[:160], sent_at=clock.utcnow()).on_conflict_do_nothing()
    )
    return bool(getattr(result, "rowcount", 0))


async def push(
    db: AsyncSession,
    user_ids: list[uuid.UUID],
    title: str,
    body: str,
    screen: str,
) -> int:
    """Отправить в фоне, не задерживая ответ сервера. Вернёт, на сколько телефонов."""
    s = sender()
    if s is None or not user_ids:
        return 0
    tokens = list(await db.scalars(select(PushToken.token).where(PushToken.user_id.in_(user_ids))))
    if not tokens:
        return 0
    messages = [Message(t, title, body[:1000], {"screen": screen}) for t in tokens]
    task = asyncio.create_task(_deliver(s, messages))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return len(messages)


async def _deliver(s: Sender, messages: list[Message]) -> None:
    dead: list[str] = []
    for m in messages:
        try:
            if not await s.send(m):
                dead.append(m.token)
        except Exception:
            log.exception("уведомление не отправлено")
    if dead:
        async with SessionLocal() as db:
            await db.execute(delete(PushToken).where(PushToken.token.in_(dead)))
            await db.commit()


async def wait_all() -> None:
    """Для тестов: дождаться отправки."""
    if _tasks:
        await asyncio.gather(*_tasks, return_exceptions=True)


def hhmm(moment: datetime) -> str:
    from app.shifts.rules import ALMATY

    return moment.astimezone(ALMATY).strftime("%H:%M")
