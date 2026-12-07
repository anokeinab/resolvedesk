"""Hash and verify passwords with Argon2id; expose a helper for detecting outdated hash parameters."""

from argon2 import PasswordHasher
from argon2.low_level import Type
from argon2.exceptions import (
    VerificationError,
    InvalidHashError,
)


# Argon2id uses a random salt and a configurable CPU/memory cost. Memory is in KiB.
password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def hash_password(password: str) -> str:
    """Generate a secure Argon2id password hash."""
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its stored hash."""
    try:
        return password_hasher.verify(password_hash, password)
    # Invalid credentials and malformed stored hashes both fail verification.
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Check whether a stored hash needs upgrading."""
    return password_hasher.check_needs_rehash(password_hash)
