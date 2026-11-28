"""Поиск по тексту и телефону, общий для всех списков."""

import re


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def name_pattern(q: str) -> str:
    """Шаблон ILIKE «содержит» (используется с escape='\\')."""
    return f"%{escape_like(q.strip())}%"


def phone_digits(q: str) -> str | None:
    """Цифры телефона для поиска «содержит» в E.164, если их достаточно (≥ 3)."""
    digits = re.sub(r"\D", "", q)
    if len(digits) < 3:
        return None
    if len(digits) == 11 and digits[0] == "8":
        digits = "7" + digits[1:]
    return digits
