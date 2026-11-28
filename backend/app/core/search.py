"""Поиск по тексту и телефону, общий для всех списков."""

import re


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def name_pattern(q: str) -> str:
    """Шаблон ILIKE «содержит» (используется с escape='\\')."""
    return f"%{escape_like(q.strip())}%"


def phone_digits(q: str) -> list[str]:
    """Варианты цифр телефона для поиска «содержит» в E.164 (нужно ≥ 3 цифр).

    Номер, набранный с 8 («8 701 …»), ищем и как есть, и с 7 в начале (как он хранится).
    """
    digits = re.sub(r"\D", "", q)
    if len(digits) < 3:
        return []
    if digits[0] == "8" and len(digits) >= 4:
        return [digits, "7" + digits[1:]]
    return [digits]
