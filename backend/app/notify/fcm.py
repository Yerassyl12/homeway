"""Отправка в Google Firebase Cloud Messaging (бесплатно).

Ключ — local/firebase/service-account.json.

Нет ключа (разработка, тесты) — уведомления просто не уходят, остальное работает.
"""

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx
import jwt

log = logging.getLogger("homeway.notify")
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 — адрес, не пароль
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"


@dataclass(frozen=True)
class Message:
    token: str
    title: str
    body: str
    data: dict[str, str]


class Sender(Protocol):
    async def send(self, message: Message) -> bool:
        """True — доставлено в Google; False — адрес больше не действует (удалить)."""
        ...


class Fcm:
    def __init__(self, key_file: Path, http: httpx.AsyncClient) -> None:
        self.key = json.loads(key_file.read_text())
        self.http = http
        self._token: tuple[str, float] | None = None

    async def _access_token(self) -> str:
        if self._token and self._token[1] > time.time() + 60:
            return self._token[0]
        now = int(time.time())
        assertion = jwt.encode(
            {
                "iss": self.key["client_email"],
                "scope": SCOPE,
                "aud": TOKEN_URL,
                "iat": now,
                "exp": now + 3600,
            },
            self.key["private_key"],
            algorithm="RS256",
        )
        r = await self.http.post(
            TOKEN_URL,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        r.raise_for_status()
        body = r.json()
        self._token = (body["access_token"], now + int(body.get("expires_in", 3600)))
        return self._token[0]

    async def send(self, message: Message) -> bool:
        url = f"https://fcm.googleapis.com/v1/projects/{self.key['project_id']}/messages:send"
        payload = {
            "message": {
                "token": message.token,
                "notification": {"title": message.title, "body": message.body},
                "data": message.data,
                "android": {"priority": "HIGH", "notification": {"channel_id": "homeway"}},
            }
        }
        r = await self.http.post(
            url, json=payload, headers={"Authorization": f"Bearer {await self._access_token()}"}
        )
        if (r.status_code in (400, 404) and "UNREGISTERED" in r.text) or r.status_code == 404:
            return False  # приложение удалили или вышли из аккаунта
        if r.status_code >= 400:
            log.warning("FCM %s: %s", r.status_code, r.text[:300])
        return True
