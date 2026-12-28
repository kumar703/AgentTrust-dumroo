"""Unit tests for SQLite database initialization, foreign keys, and constraints."""

import os
import sqlite3
import pytest
from app.database.db import get_db_path, init_db, managed_conn
from app.database.models import create_tables, get_all_agents, get_agent_by_id


@pytest.fixture
def temp_db(tmp_path):
    db_file = tmp_path / "test_agenttrust.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("PRAGMA foreign_keys = ON")
    create_tables(conn)
    yield conn
    conn.close()


def test_database_creation(temp_db):
    cur = temp_db.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = {row[0] for row in cur.fetchall()}
    assert "agents" in tables
    assert "agent_capabilities" in tables
    assert "agent_permissions" in tables
    assert "audit_logs" in tables


def test_foreign_key_enforcement(temp_db):
    cur = temp_db.cursor()
    # Inserting into agent_capabilities with non-existent agent_id should raise IntegrityError due to PRAGMA foreign_keys = ON
    with pytest.raises(sqlite3.IntegrityError):
        cur.execute(
            "INSERT INTO agent_capabilities (agent_id, capability) VALUES (?, ?)",
            ("non-existent-agent", "search"),
        )
        temp_db.commit()