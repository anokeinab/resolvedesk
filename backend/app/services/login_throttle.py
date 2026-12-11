"""Persist bounded login-attempt counters in SQLite across process restarts."""

import hashlib
import time

from backend.app.database.connection import db

WINDOW_SECONDS = 15 * 60
ACCOUNT_IP_LIMIT = 5
IP_LIMIT = 30


def reserve_login_attempt(username: str, ip: str) -> int:
    """Reserve an attempt atomically; return retry seconds if throttled, else zero.

    Fixed windows begin with the first attempt for each key. Count all validly
    shaped attempts, including successful logins, before expensive hashing.
    Only digests of throttle keys are stored; no passwords are collected.
    """
    now = int(time.time())
    keys = [
        (f"account-ip:{ip}:{username.strip().lower()}", ACCOUNT_IP_LIMIT),
        (f"ip:{ip}", IP_LIMIT),
    ]
    with db() as conn:
        # Serialize reservation and counter changes across local workers.
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM login_attempts WHERE expires_at <= ?", (now,))
        counters = []
        retry_after = 0
        for key, limit in keys:
            digest = hashlib.sha256(key.encode()).hexdigest()
            row = conn.execute(
                "SELECT attempts, expires_at FROM login_attempts WHERE bucket = ?", (digest,)
            ).fetchone()
            if row and row["attempts"] >= limit:
                retry_after = max(retry_after, row["expires_at"] - now)
            counters.append((digest, row))
        if retry_after:
            return retry_after
        for digest, row in counters:
            if row:
                conn.execute("UPDATE login_attempts SET attempts = attempts + 1 WHERE bucket = ?", (digest,))
            else:
                conn.execute(
                    "INSERT INTO login_attempts (bucket, attempts, expires_at) VALUES (?, 1, ?)",
                    (digest, now + WINDOW_SECONDS),
                )
    return 0
