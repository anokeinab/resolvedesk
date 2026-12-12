"""Unit tests for Argon2id password hashing, verification, salts and rehash checks."""

from backend.app.core.security import (
    hash_password,
    verify_password,
    needs_rehash,
)


def test_password_hashing():
    """Verify that the stored value differs from plaintext and identifies Argon2id."""
    # Fixed dummy password for the test, never a real user credential.
    password = "TestPassword123!"
    hashed = hash_password(password)

    assert hashed != password
    assert hashed.startswith("$argon2id$")


def test_correct_password():
    """Accept a password that matches its hash."""
    password = "TestPassword123!"
    hashed = hash_password(password)

    assert verify_password(password, hashed) is True


def test_incorrect_password():
    """Reject a password that does not match the stored hash."""
    hashed = hash_password("TestPassword123!")

    assert verify_password("WrongPassword", hashed) is False


def test_unique_salt():
    """Ensure hashing the same password twice produces different encoded hashes."""
    password = "TestPassword123!"

    assert hash_password(password) != hash_password(password)


def test_invalid_hash():
    """Reject malformed hashes without propagating a verification exception."""
    assert verify_password("password", "invalid_hash") is False


def test_needs_rehash():
    """Confirm newly generated hashes match the configured parameters."""
    hashed = hash_password("TestPassword123!")

    assert needs_rehash(hashed) is False
