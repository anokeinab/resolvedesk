from backend.app.core.security import (
    hash_password,
    verify_password,
    needs_rehash,
)


def test_password_hashing():
    password = "TestPassword123!"
    hashed = hash_password(password)

    assert hashed != password
    assert hashed.startswith("$argon2id$")


def test_correct_password():
    password = "TestPassword123!"
    hashed = hash_password(password)

    assert verify_password(password, hashed) is True


def test_incorrect_password():
    hashed = hash_password("TestPassword123!")

    assert verify_password("WrongPassword", hashed) is False


def test_unique_salt():
    password = "TestPassword123!"

    assert hash_password(password) != hash_password(password)


def test_invalid_hash():
    assert verify_password("password", "invalid_hash") is False


def test_needs_rehash():
    hashed = hash_password("TestPassword123!")

    assert needs_rehash(hashed) is False
