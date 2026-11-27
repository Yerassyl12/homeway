"""Нормализация казахстанских номеров телефонов в формат E.164 (+7XXXXXXXXXX)."""

import re

from fastapi import status

from app.core.errors import DomainError

_ALLOWED = re.compile(r"^[\d\s()+\-]+$")


class InvalidPhoneError(DomainError):
    def __init__(self) -> None:
        super().__init__(
            "invalid_phone",
            "Неверный номер телефона. Пример: +7 701 123 45 67",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )


def normalize_phone(raw: str) -> str:
    """Принимает «8 701 123 45 67», «+7 (701) 123-45-67», «7011234567» и т.п.

    Возвращает «+77011234567». Номера других стран (не +7) не принимаются.
    """
    text = raw.strip()
    if not text or not _ALLOWED.match(text):
        raise InvalidPhoneError
    has_plus = text.startswith("+")
    digits = re.sub(r"\D", "", text)

    if len(digits) == 11 and digits[0] == "7":
        national = digits[1:]
    elif len(digits) == 11 and digits[0] == "8" and not has_plus:
        national = digits[1:]
    elif len(digits) == 10 and not has_plus:
        national = digits
    else:
        raise InvalidPhoneError

    if national[0] in "01":
        raise InvalidPhoneError
    return f"+7{national}"
