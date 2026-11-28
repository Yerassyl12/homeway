"""Polyline6 (формат линий Valhalla): кодирование и декодирование. Точность 1e-6."""

PRECISION = 1e6


def decode(encoded: str) -> list[tuple[float, float]]:
    """Строка → [(lat, lon), …]."""
    coords: list[tuple[float, float]] = []
    index = lat = lon = 0
    while index < len(encoded):
        for axis in range(2):
            shift = result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if axis == 0:
                lat += delta
            else:
                lon += delta
        coords.append((lat / PRECISION, lon / PRECISION))
    return coords


def _encode_value(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    out = []
    while value >= 0x20:
        out.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5
    out.append(chr(value + 63))
    return "".join(out)


def encode(coords: list[tuple[float, float]]) -> str:
    out = []
    prev_lat = prev_lon = 0
    for lat, lon in coords:
        ilat, ilon = round(lat * PRECISION), round(lon * PRECISION)
        out.append(_encode_value(ilat - prev_lat))
        out.append(_encode_value(ilon - prev_lon))
        prev_lat, prev_lon = ilat, ilon
    return "".join(out)


def join(shapes: list[str]) -> str:
    """Склеить линии отрезков в одну (стык не дублируется)."""
    coords: list[tuple[float, float]] = []
    for shape in shapes:
        part = decode(shape)
        if coords and part and coords[-1] == part[0]:
            part = part[1:]
        coords.extend(part)
    return encode(coords)
