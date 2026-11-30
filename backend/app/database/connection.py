from contextlib import contextmanager
import sqlite3
from backend.app.core import config

@contextmanager
def db():
    conn = sqlite3.connect(config.DB)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            requester TEXT NOT NULL, category TEXT NOT NULL, priority TEXT NOT NULL,
            description TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Open',
            assignee TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
