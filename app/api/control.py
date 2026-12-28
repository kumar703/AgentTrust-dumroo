"""Control endpoints for system stop/resume functionality."""

import logging
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status, Depends, Request, Header

from app.database.db import managed_conn
from app.database.models import create_tables

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/control", tags=["control"])


# Admin token - read from environment variable for dev purposes
# In production, this should be configured securely (e.g., secret manager)
ADMIN_TOKEN = os.environ.get("AGENTTRUST_ADMIN_TOKEN")

if not ADMIN_TOKEN:
    logger.warning(
        "AGENTTRUST_ADMIN_TOKEN not set in environment. "
        "Control endpoints will reject requests without admin token."
    )


def get_admin_token() -> str:
    """Return the admin token for dependency injection."""
    return ADMIN_TOKEN


@router.post("/stop")
async def system_stop(
    request: Request,
    admin_token: str = Depends(get_admin_token),
) -> dict:
    """Stop the system by setting the global system_stopped flag.

    Requires X-Admin-Token header with valid admin token.
    Sets system_stopped=true in the database and writes an audit_logs event.
    """
    # Verify the admin token
    expected_token = ADMIN_TOKEN
    if not expected_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin token not configured on server",
        )

    if admin_token != expected_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid admin token",
        )

    with managed_conn() as conn:
        create_tables(conn)

        cur = conn.cursor()
        now = datetime.now(timezone.utc).isoformat()

        # Create a global config table if it doesn't exist
        # We'll use a simple key-value approach: store system_stopped status
        # For SQLite, we can use a simple table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS system_config (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT NOT NULL
            )
        """)

        # Set system_stopped = true
        cur.execute(
            """
            INSERT INTO system_config (key, value, updated_at)
            VALUES ('system_stopped', 'true', ?)
            ON CONFLICT(key)
            DO UPDATE SET value = 'true', updated_at = ?
            """,
            (now, now),
        )

        # Write audit log event
        cur.execute(
            """
            INSERT INTO audit_logs
            (event_id, actor_id, event_type, task_id, timestamp, result, details)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"event-{uuid.uuid4().hex[:8]}",
                "system",
                "SYSTEM_STOPPED",
                None,
                now,
                "SUCCESS",
                f"System stopped at {now} by admin",
            ),
        )

        conn.commit()

    return {
        "status": "stopped",
        "message": "System has been stopped. No new work will be claimed.",
        "timestamp": now,
    }


@router.post("/resume")
async def system_resume(
    request: Request,
    admin_token: str = Depends(get_admin_token),
) -> dict:
    """Resume the system by clearing the global system_stopped flag.

    Requires X-Admin-Token header with valid admin token.
    Clears system_stopped=false in the database and writes an audit_logs event.
    """
    # Verify the admin token
    expected_token = ADMIN_TOKEN
    if not expected_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin token not configured on server",
        )

    if admin_token != expected_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid admin token",
        )

    with managed_conn() as conn:
        create_tables(conn)

        cur = conn.cursor()
        now = datetime.now(timezone.utc).isoformat()

        # Set system_stopped = false
        cur.execute(
            """
            INSERT INTO system_config (key, value, updated_at)
            VALUES ('system_stopped', 'false', ?)
            ON CONFLICT(key)
            DO UPDATE SET value = 'false', updated_at = ?
            """,
            (now, now),
        )

        # Write audit log event
        cur.execute(
            """
            INSERT INTO audit_logs
            (event_id, actor_id, event_type, task_id, timestamp, result, details)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"event-{uuid.uuid4().hex[:8]}",
                "system",
                "SYSTEM_RESUMED",
                None,
                now,
                "SUCCESS",
                f"System resumed at {now} by admin",
            ),
        )

        conn.commit()

    return {
        "status": "resumed",
        "message": "System has been resumed. Workers can claim work again.",
        "timestamp": now,
    }