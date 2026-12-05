"""Отправка в Google: вход по ключу, сообщение, «адрес больше не действует»."""

import json
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.notify.fcm import Fcm, Message


def key_file(tmp_path: Path) -> Path:
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    path = tmp_path / "sa.json"
    path.write_text(
        json.dumps({"project_id": "hw", "client_email": "a@hw.iam", "private_key": pem.decode()})
    )
    return path


async def test_sends_and_reuses_login(tmp_path: Path) -> None:
    calls: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        calls.append(r)
        if r.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "AT", "expires_in": 3600})
        token = json.loads(r.content)["message"]["token"]
        if token == "gone":
            return httpx.Response(404, json={"error": {"status": "NOT_FOUND"}})
        if token == "bad":
            return httpx.Response(500, text="oops")
        return httpx.Response(200, json={"name": "ok"})

    fcm = Fcm(key_file(tmp_path), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await fcm.send(Message("t1", "Заголовок", "Текст", {"screen": "plan"}))
    assert await fcm.send(Message("bad", "a", "b", {}))  # сбой Google — адрес не удаляем
    assert not await fcm.send(Message("gone", "a", "b", {}))
    logins = [c for c in calls if c.url.host == "oauth2.googleapis.com"]
    assert len(logins) == 1  # вход один раз на час
    sent = json.loads(calls[1].content)["message"]
    assert sent["notification"] == {"title": "Заголовок", "body": "Текст"}
    assert sent["android"]["notification"]["channel_id"] == "homeway"
    assert calls[1].headers["Authorization"] == "Bearer AT"
    assert str(calls[1].url).endswith("/projects/hw/messages:send")
