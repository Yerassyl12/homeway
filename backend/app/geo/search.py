"""Поиск по написанному адресу («Панфилова 26») в своей базе адресов — без внешних сервисов."""

import re

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Слова-типы улиц: в запросе их пишут как угодно («ул.», «улица», «пр-т»), сравниваем без них.
_TYPES = {
    "улица", "ул", "проспект", "просп", "пр", "прт", "пр-т", "переулок", "пер", "бульвар",
    "бул", "б-р", "шоссе", "ш", "площадь", "пл", "проезд", "тупик", "микрорайон", "мкр",
    "мкрн", "мк", "жк", "көшесі", "көш", "даңғылы", "даң", "ықшамауданы", "шағын", "ауданы",
    "street", "st", "avenue", "ave", "дом", "д",
}  # fmt: skip
_WORD = re.compile(r"[0-9a-zа-яёәғқңөұүһі\-]+", re.IGNORECASE)
_NUMBER = re.compile(r"^\d+[а-яa-z]?(/\d+[а-яa-z]?)?$", re.IGNORECASE)


def street_key(name: str) -> str:
    words = [w for w in _WORD.findall(name.lower().replace("ё", "е")) if w not in _TYPES]
    return " ".join(words)


def number_key(value: str) -> str:
    return re.sub(r"[\s\-]", "", value.lower().replace("ё", "е"))


def split(query: str) -> tuple[str, str | None]:
    """«ул. Панфилова, 26 б» → («панфилова», «26б»). Номер — последнее «число[буква][/число]»."""
    raw = query.lower().replace("ё", "е")
    raw = re.sub(r"(\d)\s+([а-яa-z])\b", r"\1\2", raw)  # «26 б» → «26б»
    words = [w for w in re.split(r"[\s,]+", raw) if w]
    for i in range(len(words) - 1, -1, -1):
        w = words[i].strip(".")
        if _NUMBER.match(w):
            rest = words[:i] + words[i + 1 :]
            return street_key(" ".join(rest)), number_key(w)
    return street_key(raw), None


class AddressHit(BaseModel):
    label: str
    lat: float
    lon: float
    exact: bool  # True — найден дом; False — только улица, точку уточнить на карте


async def search(db: AsyncSession, query: str, limit: int = 5) -> list[AddressHit]:
    street, number = split(query)
    if len(street) < 2:
        return []
    hits: list[AddressHit] = []
    if number:
        rows = await db.execute(
            text(
                """
                WITH same_number AS MATERIALIZED (
                    SELECT * FROM addresses WHERE number_key = :n  -- сначала дома с этим номером
                )
                SELECT DISTINCT ON (street_key, number_key) street, housenumber, lat, lon,
                       word_similarity(:s, street_key) AS score
                FROM same_number
                WHERE :s <% street_key
                ORDER BY street_key, number_key, id
                """
            ),
            {"s": street, "n": number},
        )
        found = sorted(rows, key=lambda r: -r.score)[:limit]
        hits = [AddressHit(label=f"{r.street}, {r.housenumber}", lat=r.lat, lon=r.lon, exact=True)
                for r in found]  # fmt: skip
    if hits:
        return hits
    # Только улица: сначала по участкам улиц (их мало — быстро), одна строка на улицу.
    rows = await db.execute(
        text(
            """
            SELECT min(street) AS street, avg(lat) AS lat, avg(lon) AS lon,
                   max(word_similarity(:s, street_key)) AS score
            FROM addresses
            WHERE housenumber IS NULL AND :s <% street_key
            GROUP BY street_key
            ORDER BY score DESC, street_key
            LIMIT :limit
            """
        ),
        {"s": street, "limit": limit},
    )
    return [AddressHit(label=r.street, lat=r.lat, lon=r.lon, exact=False) for r in rows]
