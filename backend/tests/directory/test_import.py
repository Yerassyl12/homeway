import io
import zipfile
from typing import Any

import pytest
from httpx import AsyncClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.directory import employees_import
from app.directory.models import Employee
from app.identity.models import Role
from tests.conftest import LoginAs
from tests.directory.factories import EmployeeFactory, VenueFactory

URL = "/api/v1/employees/import"
HEAD = ["Заведение", "Имя", "Телефон", "Должность", "Адрес", "Подсказка"]
HOME = "43.262281, 76.922389"


def xlsx(*rows: list[Any], head: list[str] = HEAD) -> bytes:
    book = Workbook()
    for row in [head, *rows]:
        book.worksheets[0].append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def send(client: AsyncClient, headers: dict[str, str], data: bytes) -> Any:
    return await client.post(f"{URL}/preview", headers=headers, files={"file": ("a.xlsx", data)})


async def count(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(Employee)) or 0


def body(preview: dict[str, Any]) -> dict[str, Any]:
    return {
        "rows": [
            {"venue_id": r["venue_id"], "employee": r["employee"]}
            for r in preview["rows"]
            if r["employee"]
        ]
    }


async def test_preview_writes_nothing_then_commit_adds_everyone(
    client: AsyncClient, login_as: LoginAs, venue_factory: VenueFactory, db: AsyncSession
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    await venue_factory(name="Алёна")
    data = xlsx(
        ["  алена ", "Асель", 77015551234, "зал", HOME, "3-й подъезд"],
        ["Алёна", "Данияр", 87015551235.0, None, "https://2gis.kz/a/geo/1/76.92,43.26", None],
        ["Алёна", "Айгуль", "+7 701 555 12 36", "", "76.922389, 43.262281", ""],
    )
    response = await send(client, headers, data)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["ready"] == 3, preview
    assert [r["row"] for r in preview["rows"]] == [2, 3, 4]
    assert await count(db) == 0

    done = await client.post(URL, headers=headers, json=body(preview))
    assert (done.status_code, done.json()) == (201, {"created": 3})
    phones = set(await db.scalars(select(Employee.phone)))
    assert phones == {"+77015551234", "+77015551235", "+77015551236"}
    events = list(
        await db.scalars(select(AuditEvent).where(AuditEvent.action == "employee.created"))
    )
    assert len(events) == 3
    assert "43.262281" not in str([e.payload for e in events])  # точного дома в журнале нет

    again = await client.post(URL, headers=headers, json=body(preview))  # двойное нажатие
    assert (again.status_code, again.json()["error"]["code"]) == (409, "import_outdated")
    assert await count(db) == 3


async def test_bad_rows_have_reasons(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    venue = await venue_factory(name="Мега")
    await venue_factory(name="Закрыто", is_active=False)
    await venue_factory(name="Двойник")
    await venue_factory(name="двойник")
    await employee_factory(venue, phone="+77010000001")
    await employee_factory(venue, phone="+77010000002", is_active=False)
    p = "+7701000001"
    cases = [
        (["Нет такого", "А", p + "1", "", HOME, ""], "нет в системе"),
        (["Закрыто", "А", p + "1", "", HOME, ""], "отключено"),
        (["Двойник", "А", p + "1", "", HOME, ""], "Несколько"),
        (["", "А", p + "1", "", HOME, ""], "Не указано заведение"),
        (["Мега", "", p + "2", "", HOME, ""], "Не указано имя"),
        (["Мега", "А", "123", "", HOME, ""], ""),
        (["Мега", "А", p + "3", "", "", ""], "Нет адреса"),
        (["Мега", "А", p + "4", "", "Абая 10", ""], "Не удалось найти точку"),
        (["Мега", "А", p + "5", "", "55.75, 37.61", ""], "вне зоны"),
        (["Мега", "А", "+77010000001", "", HOME, ""], "уже есть"),
        (["Мега", "А", "+77010000002", "", HOME, ""], "среди убранных"),
        (["Мега", "А", p + "6", "я" * 101, HOME, ""], "длинный"),
        (["Мега", "Верный", p + "7", "", HOME, ""], None),
        (["Мега", "Повтор", p + "7", "", HOME, ""], "Повтор строки 14"),
    ]
    out = (await send(client, headers, xlsx(*[c[0] for c in cases]))).json()
    assert out["ready"] == 1
    for (row, expected), got in zip(cases, out["rows"], strict=True):
        if expected is None:
            assert got["errors"] == [] and got["employee"], row
        else:
            assert got["employee"] is None and expected in " ".join(got["errors"]), (row, got)
            assert got["errors"], row


async def test_one_bad_row_on_commit_adds_nobody(
    client: AsyncClient, login_as: LoginAs, venue_factory: VenueFactory, db: AsyncSession
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    venue = await venue_factory(name="Мега")
    data = xlsx(
        ["Мега", "А", "+77010000011", "", HOME, ""], ["Мега", "Б", "+77010000012", "", HOME, ""]
    )
    payload = body((await send(client, headers, data)).json())
    payload["rows"][1]["employee"]["phone"] = payload["rows"][0]["employee"]["phone"]
    assert (await client.post(URL, headers=headers, json=payload)).status_code == 409
    venue.is_active = False
    await db.flush()
    payload["rows"].pop()
    assert (await client.post(URL, headers=headers, json=payload)).status_code == 409
    found = await db.scalar(select(func.count()).where(AuditEvent.action == "employee.created"))
    assert (found, await count(db)) == (0, 0)


@pytest.mark.parametrize("role", [Role.VENUE_ADMIN, Role.DRIVER])
async def test_only_company_admin(client: AsyncClient, login_as: LoginAs, role: Role) -> None:
    _, headers = await login_as(role)
    assert (await send(client, headers, xlsx(["a"]))).status_code == 403
    assert (await client.get(f"{URL}/template", headers=headers)).status_code == 403
    item = {
        "venue_id": "00000000-0000-0000-0000-000000000000",
        "employee": {
            "full_name": "А",
            "phone": "+77010000011",
            "home": {"point": {"lat": 43.26, "lon": 76.92}, "source": "coordinates"},
        },
    }
    response = await client.post(URL, headers=headers, json={"rows": [item]})
    assert response.status_code == 403


async def test_bad_files(
    client: AsyncClient, login_as: LoginAs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", b"0" * (51 * 1024 * 1024))
    files = [b"hello", xlsx(), xlsx(["x"], head=["Имя"]), bomb.getvalue(), b"0" * (2097153)]
    for data in files:
        response = await send(client, headers, data)
        assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_file")
    monkeypatch.setattr(employees_import, "MAX_ROWS", 1)
    row = ["М", "А", "1", "", HOME, ""]
    assert (await send(client, headers, xlsx(row, row))).status_code == 422
    # строка 7 при MAX_ROWS*5 = 5 — слишком много пустых строк
    assert (await send(client, headers, xlsx(*[[None]] * 6, row))).status_code == 422


async def test_template_is_readable_back(client: AsyncClient, login_as: LoginAs) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    response = await client.get(f"{URL}/template", headers=headers)
    book = load_workbook(io.BytesIO(response.content))
    sheet = book.worksheets[0]
    for column, value in enumerate(["Мега", "А", "+77010000011", "", HOME, ""], start=1):
        sheet.cell(row=2, column=column, value=value)
    out = io.BytesIO()
    book.save(out)
    rows = employees_import.read_rows(out.getvalue())
    assert [(n, v["Имя"], v["Телефон"]) for n, v in rows] == [(2, "А", "+77010000011")]
