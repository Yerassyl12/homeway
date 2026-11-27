import pytest

from app.identity.phone import InvalidPhoneError, normalize_phone


@pytest.mark.parametrize(
    "raw",
    [
        "+77011234567",
        "+7 701 123 45 67",
        "+7 (701) 123-45-67",
        "8 701 123 45 67",
        "87011234567",
        "77011234567",
        "7011234567",
        "  8(701)123-45-67  ",
    ],
)
def test_all_common_formats_normalize_to_same_e164(raw: str) -> None:
    assert normalize_phone(raw) == "+77011234567"


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "abc",
        "12345",
        "+1 202 555 0143",  # не +7
        "+7701123456",  # 9 цифр после кода
        "+770112345678",  # 11 цифр после кода
        "+7 001 123 45 67",  # номер не может начинаться с 0
        "8 701 123 45 6a",
    ],
)
def test_invalid_numbers_are_rejected(raw: str) -> None:
    with pytest.raises(InvalidPhoneError):
        normalize_phone(raw)


def test_invalid_phone_error_has_code_for_api() -> None:
    with pytest.raises(InvalidPhoneError) as exc_info:
        normalize_phone("123")

    assert exc_info.value.code == "invalid_phone"
    assert exc_info.value.status_code == 422
