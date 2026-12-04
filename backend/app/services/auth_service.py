import hashlib
import secrets
import time

from backend.app.database.connection import db
from backend.app.core.security import (
    hash_password,
    verify_password,
)


SESSION_DURATION = 8 * 60 * 60

DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def authenticate_user(username: str, password: str):
    with db() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE username = ?",
            (username.strip(),),
        ).fetchone()

    stored_hash = user["password_hash"] if user else DUMMY_HASH

    valid = verify_password(password, stored_hash)

    if not valid or user is None or not user["is_active"]:
        return None

    return {
        "id": user["id"],
        "username": user["username"],
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
    }


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    expires_at = now + SESSION_DURATION

    with db() as conn:
        conn.execute(
            "DELETE FROM sessions WHERE expires_at <= ?",
            (now,),
        )

        conn.execute(
            """
            INSERT INTO sessions (
                token_hash, user_id, created_at, expires_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (hash_token(token), user_id, now, expires_at),
        )

    return token


def get_session_user(token: str):
    with db() as conn:
        user = conn.execute(
            """
            SELECT
                users.id,
                users.username,
                users.full_name,
                users.email,
                users.role
            FROM sessions
            JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ?
                AND sessions.expires_at > ?
                AND users.is_active = 1
            """,
            (hash_token(token), int(time.time())),
        ).fetchone()

    return dict(user) if user else None


def delete_session(token: str):
    with db() as conn:
        conn.execute(
            "DELETE FROM sessions WHERE token_hash = ?",
            (hash_token(token),),
        )
