from app.core.security import (
    TEMP_PASSWORD_ALPHABET,
    generate_temp_password,
    hash_password,
    verify_password,
)


def test_hash_is_argon2id_and_not_plain_text() -> None:
    hashed = hash_password("секретный-пароль")

    assert hashed.startswith("$argon2id$")
    assert "секретный-пароль" not in hashed


def test_verify_accepts_correct_and_rejects_wrong_password() -> None:
    hashed = hash_password("correct-horse")

    assert verify_password("correct-horse", hashed) is True
    assert verify_password("wrong-horse", hashed) is False


def test_verify_returns_false_for_garbage_hash() -> None:
    assert verify_password("anything", "not-a-real-hash") is False


def test_same_password_gives_different_hashes() -> None:
    assert hash_password("same") != hash_password("same")


def test_temp_password_length_and_alphabet() -> None:
    for _ in range(200):
        pw = generate_temp_password()
        assert len(pw) == 10
        assert set(pw) <= set(TEMP_PASSWORD_ALPHABET)


def test_temp_password_alphabet_has_no_lookalike_characters() -> None:
    assert not set("0O1lI") & set(TEMP_PASSWORD_ALPHABET)


def test_temp_passwords_are_not_repeated() -> None:
    passwords = {generate_temp_password() for _ in range(500)}

    assert len(passwords) == 500
