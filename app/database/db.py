"""SQLite database connection manager for AgentTrust."""

import sqlite3
import os
from contextlib import contextmanager

DATABASE_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "instance", "agenttrust.db")


def get_db_path(custom_path: str | None = None) -> str:
    """Return the absolute database path, creating parent dirs if needed."""
    if custom_path:
        path = custom_path
    else:
        path = DATABASE_PATH
    parent = os.path.dirname(path)
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)
    return path


def init_db(custom_path: str | None = None) -> sqlite3.Connection:
    """Initialize the database and return a connection with foreign keys enabled."""
    path = get_db_path(custom_path)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


@contextmanager
def managed_conn(custom_path: str | None = None):
    """Context manager providing a transaction-scoped connection."""
    conn = sqlite3.connect(get_db_path(custom_path))
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()