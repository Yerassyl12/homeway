from enum import StrEnum

from pydantic import BaseModel, Field


class LocationSource(StrEnum):
    TWOGIS_LINK = "2gis_link"
    COORDINATES = "coordinates"
    MAP_PIN = "map_pin"
    ADDRESS = "address"  # нашли по написанному адресу (поиск по карте OpenStreetMap)


class Point(BaseModel):
    """Точка WGS 84. В API всегда {lat, lon}."""

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ParsedLocation(BaseModel):
    lat: float
    lon: float
    source: LocationSource
    # Полная ссылка 2GIS (для коротких — раскрытая), чтобы сохранить её в карточке.
    link: str | None = None
    # True — в ссылке был только центр карты, а не сам объект: точку надо проверить.
    approximate: bool = False
