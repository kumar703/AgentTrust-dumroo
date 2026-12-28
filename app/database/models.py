"""SQLite database models for AgentTrust.

Tables (Phase 1):
- agents
- agent_capabilities
- agent_permissions
- audit_logs

Tables (Phase 2 additions):
- nonces (replay protection)

Tables (Phase 3 additions):
- tasks (task information and status)
- task_assignments (agent assignments)
- task_results (submitted outputs)
- verifications (independent verification records)
"""

import json

import sqlite3
from datetime import datetime, timezone, timedelta


def create_tables(conn: sqlite3.Connection):
    """Create all required tables if they do not already exist."""
    cur = conn.cursor()

    # ---- agents table ----
    cur.execute("""
        CREATE TABLE IF NOT EXISTS agents (
            agent_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            owner_id TEXT NOT NULL,
            public_key_pem TEXT NOT NULL,
            version TEXT NOT NULL DEFAULT '1.0.0',
            reputation INTEGER NOT NULL DEFAULT 50,
            identity_status TEXT NOT NULL DEFAULT 'pending',
            status TEXT NOT NULL DEFAULT 'active',
            last_seen_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    # ---- agent_capabilities table ----
    cur.execute("""
        CREATE TABLE IF NOT EXISTS agent_capabilities (
            agent_id TEXT NOT NULL,
            capability TEXT NOT NULL,
            PRIMARY KEY (agent_id, capability),
            FOREIGN KEY (agent_id) REFERENCES agents(agent_id) ON DELETE CASCADE
        )
    """)

    # ---- agent_permissions table ----
    cur.execute("""
        CREATE TABLE IF NOT EXISTS agent_permissions (
            agent_id TEXT NOT NULL,
            permission TEXT NOT NULL,
            PRIMARY KEY (agent_id, permission),
            FOREIGN KEY (agent_id) REFERENCES agents(agent_id) ON DELETE CASCADE
        )
    """)

    # ---- audit_logs table ----
    cur.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            event_id TEXT PRIMARY KEY,
            actor_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            task_id TEXT,
            timestamp TEXT NOT NULL,
            result TEXT NOT NULL,
            details TEXT,
            FOREIGN KEY (actor_id) REFERENCES agents(agent_id)
        )
    """)

    # Create indexes for performance
    cur.execute("CREATE INDEX IF NOT EXISTS idx_agents_public_key ON agents(public_key_pem)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_agents_status ON agents(status)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_agents_identity_status ON agents(identity_status)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_logs(actor_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_event ON audit_logs(event_type)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_logs(timestamp)")

    # ---- nonces table for replay protection ----
    cur.execute("""
        CREATE TABLE IF NOT EXISTS nonces (
            agent_id TEXT NOT NULL,
            nonce TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (agent_id, nonce),
            FOREIGN KEY (agent_id) REFERENCES agents(agent_id) ON DELETE CASCADE
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_nonces_created_at ON nonces(created_at)")

    # ---- reputation events table for audit trail ----
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reputation_events (
            event_id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            task_id TEXT,
            previous_reputation INTEGER NOT NULL,
            change_amount INTEGER NOT NULL,
            new_reputation INTEGER NOT NULL,
            reason TEXT NOT NULL,
            related_verification_id TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (agent_id) REFERENCES agents(agent_id) ON DELETE CASCADE,
            FOREIGN KEY (task_id) REFERENCES tasks(task_id),
            FOREIGN KEY (related_verification_id) REFERENCES verifications(verification_id)
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_reputation_events_agent ON reputation_events(agent_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_reputation_events_task ON reputation_events(task_id)")

    # ---- system config table for global state (system_stopped flag) ----
    cur.execute("""
        CREATE TABLE IF NOT EXISTS system_config (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TEXT NOT NULL
        )
    """)

    conn.commit()


def get_all_agents(conn: sqlite3.Connection):
    """Return all agents as tuples (agent_id, name, reputation, status)."""
    cur = conn.cursor()
    cur.execute(
        "SELECT agent_id, name, reputation, status FROM agents"
    )
    return cur.fetchall()


def get_agent_by_id(conn: sqlite3.Connection, agent_id: str):
    """Return agent tuple or None."""
    cur = conn.cursor()
    cur.execute(
        "SELECT agent_id, name, owner_id, public_key_pem, version, reputation, identity_status, status, last_seen_at, created_at, updated_at FROM agents WHERE agent_id = ?",
        (agent_id,),
    )
    return cur.fetchone()


def get_agent_by_public_key(conn: sqlite3.Connection, public_key_pem: str):
    """Return existing agent with matching public key, or None."""
    cur = conn.cursor()
    cur.execute(
        "SELECT agent_id FROM agents WHERE public_key_pem = ?",
        (public_key_pem,),
    )
    return cur.fetchone()


def insert_nonce(conn: sqlite3.Connection, agent_id: str, nonce: str, timestamp: str) -> bool:
    """Insert a nonce for replay protection.

    Returns True if the nonce was inserted (new), False if it was a duplicate.
    Uses atomic INSERT to prevent concurrent replay attacks.
    """
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO nonces (agent_id, nonce, created_at) VALUES (?, ?, ?)",
            (agent_id, nonce, timestamp),
        )
        return True
    except sqlite3.IntegrityError:
        # Duplicate nonce
        return False


def prune_expired_nonces(conn: sqlite3.Connection, max_age_seconds: int = 3600):
    """Remove nonces older than the specified age in seconds.

    This should be called periodically to clean up old nonces.
    """
    cur = conn.cursor()
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=max_age_seconds)).isoformat()
    cur.execute("DELETE FROM nonces WHERE created_at < ?", (cutoff,))
    conn.commit()


def update_identity_status(conn: sqlite3.Connection, agent_id: str, status: str):
    """Update an agent's identity status."""
    cur = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()
    cur.execute(
        "UPDATE agents SET identity_status = ?, updated_at = ? WHERE agent_id = ?",
        (status, now, agent_id),
    )
    conn.commit()


def update_last_seen(conn: sqlite3.Connection, agent_id: str, timestamp: str):
    """Update an agent's last_seen_at timestamp."""
    cur = conn.cursor()
    cur.execute(
        "UPDATE agents SET last_seen_at = ?, updated_at = ? WHERE agent_id = ?",
        (timestamp, timestamp, agent_id),
    )
    # Don't commit/close here - the caller manages the transaction
    # conn.commit() is handled by the caller


def create_task(conn: sqlite3.Connection, title: str, description: str, task_type: str, required_capabilities: list[str] = None, created_by: str = None) -> str:
    """Create a new task and return the task_id."""
    import uuid
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tasks
        (task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            task_id,
            title,
            description,
            task_type,
            "CREATED",
            json.dumps(required_capabilities) if required_capabilities else None,
            created_by,
            now,
            now,
        ),
    )
    conn.commit()
    return task_id


def get_task(conn: sqlite3.Connection, task_id: str):
    """Return task tuple or None."""
    cur = conn.cursor()
    cur.execute(
        "SELECT task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at FROM tasks WHERE task_id = ?",
        (task_id,),
    )
    return cur.fetchone()


def get_all_tasks(conn: sqlite3.Connection):
    """Return all tasks."""
    cur = conn.cursor()
    cur.execute("SELECT task_id, title, description, task_type, status, created_at FROM tasks")
    return cur.fetchall()


def update_task_status(conn: sqlite3.Connection, task_id: str, status: str) -> bool:
    """Update a task's status. Returns True if successful."""
    cur = conn.cursor()
    # Check if task exists
    task = get_task(conn, task_id)
    if task is None:
        return False
    now = datetime.now(timezone.utc).isoformat()
    cur.execute(
        "UPDATE tasks SET status = ?, updated_at = ? WHERE task_id = ?",
        (status, now, task_id),
    )
    conn.commit()
    return True


def assign_task(conn: sqlite3.Connection, task_id: str, agent_id: str) -> bool:
    """Assign a task to an agent. Returns True if assignment succeeded (agent wasn't already assigned)."""
    cur = conn.cursor()
    # Check if task exists and is in a state that can be assigned
    task = get_task(conn, task_id)
    if task is None:
        return False
    if task[4] not in ("CREATED", "FAILED", "CANCELLED"):
        # Task is already assigned or running/completed
        return False
    # Check if agent already has this task assigned
    cur.execute("SELECT agent_id FROM task_assignments WHERE task_id = ?", (task_id,))
    if cur.fetchone():
        return False  # Already assigned
    # Check agent has required capabilities
    if task[5]:  # required_capabilities is not None
        import json
        required_caps = json.loads(task[5])
        agent_caps = get_agent_capabilities(conn, agent_id)
        if not all(cap in agent_caps for cap in required_caps):
            return False  # Agent lacks required capabilities
    # Create assignment
    cur.execute(
        "INSERT INTO task_assignments (task_id, agent_id, assigned_at) VALUES (?, ?, ?)",
        (task_id, agent_id, datetime.now(timezone.utc).isoformat()),
    )
    # Update task status to ASSIGNED
    cur.execute(
        "UPDATE tasks SET status = 'ASSIGNED', updated_at = ? WHERE task_id = ?",
        (datetime.now(timezone.utc).isoformat(), task_id),
    )
    conn.commit()
    return True


def get_agent_capabilities(conn: sqlite3.Connection, agent_id: str) -> list[str]:
    """Return all capabilities registered for an agent."""
    cur = conn.cursor()
    cur.execute(
        "SELECT capability FROM agent_capabilities WHERE agent_id = ?",
        (agent_id,),
    )
    return [row[0] for row in cur.fetchall()]


def submit_task_result(conn: sqlite3.Connection, task_id: str, agent_id: str, result: dict) -> bool:
    """Submit a task result. Returns True if successful.

    Integrates with the reputation engine to update agent reputation
    based on verification status. Reputation changes only occur after
    valid verification outcomes.
    """
    import uuid
    from datetime import datetime, timezone
    from app.services.reputation_engine import (
        record_reputation_change,
        compute_reputation_change,
    )

    cur = conn.cursor()
    # Check task exists and is assigned to this agent or in a state that can receive results
    task = get_task(conn, task_id)
    if task is None:
        return False
    if task[4] not in ("RUNNING", "COMPLETED"):
        return False
    # Verify assignment
    cur.execute("SELECT agent_id FROM task_assignments WHERE task_id = ?", (task_id,))
    assignment = cur.fetchone()
    if not assignment or assignment[0] != agent_id:
        return False
    # Check verification status before updating reputation
    verification = get_verification(conn, task_id)
    verification_status = verification["verification_status"] if verification else None

    # Determine if submission is dishonest based on result data and verification
    result_data = result if isinstance(result, dict) else json.loads(result) if result else {}
    is_dishonest = result_data.get("fraudulent", False) if isinstance(result, dict) else False
    is_fake_review = result_data.get("fake_review", False) if isinstance(result, dict) else False
    evidence_quality = result_data.get("evidence_quality", "normal") if isinstance(result, dict) else "normal"

    # Compute reputation change using the reputation engine
    change_amount, reason = compute_reputation_change(
        verification_status=verification_status,
        is_dishonest=is_dishonest,
        is_fake_review=is_fake_review,
        evidence_quality=evidence_quality,
    )

    # Record the reputation change (this updates agent reputation and records the event)
    record_reputation_change(
        conn=conn,
        agent_id=agent_id,
        task_id=task_id,
        verification_status=verification_status,
        is_dishonest=is_dishonest,
        is_fake_review=is_fake_review,
        evidence_quality=evidence_quality,
    )

    # Update task status to COMPLETED
    now = datetime.now(timezone.utc).isoformat()
    cur.execute(
        "UPDATE tasks SET status = 'COMPLETED', updated_at = ? WHERE task_id = ?",
        (now, task_id),
    )
    # Insert result
    cur.execute(
        """
        INSERT INTO task_results
        (result_id, task_id, agent_id, result_data, submitted_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            f"result-{uuid.uuid4().hex[:8]}",
            task_id,
            agent_id,
            json.dumps(result),
            now,
        ),
    )
    # Insert audit log
    cur.execute(
        """
        INSERT INTO audit_logs
        (event_id, actor_id, event_type, task_id, timestamp, result, details)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"event-{uuid.uuid4().hex[:8]}",
            agent_id,
            "TASK_SUBMITTED",
            task_id,
            now,
            "SUCCESS",
            f"Agent {agent_id} submitted result for task {task_id}",
        ),
    )
    conn.commit()
    return True


def submit_task_failure(conn: sqlite3.Connection, task_id: str, agent_id: str, error: str) -> bool:
    """Submit a task failure. Returns True if successful."""
    cur = conn.cursor()
    # Check task exists and is assigned to this agent
    task = get_task(conn, task_id)
    if task is None:
        return False
    if task[4] not in ("RUNNING",):
        return False
    # Verify assignment
    cur.execute("SELECT agent_id FROM task_assignments WHERE task_id = ?", (task_id,))
    assignment = cur.fetchone()
    if not assignment or assignment[0] != agent_id:
        return False
    # Update task status to FAILED
    now = datetime.now(timezone.utc).isoformat()
    cur.execute(
        "UPDATE tasks SET status = 'FAILED', updated_at = ? WHERE task_id = ?",
        (now, task_id),
    )
    # Insert failure record
    cur.execute(
        """
        INSERT INTO task_failures
        (failure_id, task_id, agent_id, error, failed_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            f"failure-{uuid.uuid4().hex[:8]}",
            task_id,
            agent_id,
            error,
            now,
        ),
    )
    # Insert audit log
    cur.execute(
        """
        INSERT INTO audit_logs
        (event_id, actor_id, event_type, task_id, timestamp, result, details)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"event-{uuid.uuid4().hex[:8]}",
            agent_id,
            "TASK_FAILED",
            task_id,
            now,
            "FAILURE",
            f"Agent {agent_id} failed task {task_id}: {error}",
        ),
    )
    conn.commit()
    return True


def cancel_task(conn: sqlite3.Connection, task_id: str, cancelled_by: str = "admin") -> bool:
    """Cancel a task. Returns True if successful."""
    cur = conn.cursor()
    # Check task exists and can be cancelled (not already completed)
    task = get_task(conn, task_id)
    if task is None:
        return False
    if task[4] in ("COMPLETED",):
        return False  # Cannot cancel completed task
    # Update task status to CANCELLED
    now = datetime.now(timezone.utc).isoformat()
    cur.execute(
        "UPDATE tasks SET status = 'CANCELLED', updated_at = ? WHERE task_id = ?",
        (now, task_id),
    )
    # Insert audit log
    cur.execute(
        """
        INSERT INTO audit_logs
        (event_id, actor_id, event_type, task_id, timestamp, result, details)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"event-{uuid.uuid4().hex[:8]}",
            cancelled_by,
            "TASK_CANCELLED",
            task_id,
            now,
            "CANCELLED",
            f"Task {task_id} cancelled by {cancelled_by}",
        ),
    )
    conn.commit()
    return True


def get_task_result(conn: sqlite3.Connection, task_id: str) -> dict | None:
    """Get the submitted result for a task."""
    cur = conn.cursor()
    cur.execute(
        "SELECT result_data FROM task_results WHERE task_id = ?",
        (task_id,),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return json.loads(row[0])


def get_task_failures(conn: sqlite3.Connection, task_id: str) -> list[dict]:
    """Get all failure records for a task."""
    cur = conn.cursor()
    cur.execute(
        "SELECT failure_id, error, failed_at FROM task_failures WHERE task_id = ?",
        (task_id,),
    )
    return [{"failure_id": row[0], "error": row[1], "failed_at": row[2]} for row in cur.fetchall()]


def get_all_task_assignments(conn: sqlite3.Connection) -> list[dict]:
    """Get all task assignments."""
    cur = conn.cursor()
    cur.execute(
        "SELECT task_id, agent_id, assigned_at FROM task_assignments"
    )
    return [{"task_id": row[0], "agent_id": row[1], "assigned_at": row[2]} for row in cur.fetchall()]


def update_verification(conn: sqlite3.Connection, task_id: str, verifier_id: str, verification_status: str, checks_passed: int = 0, checks_failed: int = 0, issues: list = None) -> bool:
    """Update verification record for a task. Returns True if successful."""
    cur = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()
    # Check if verification already exists
    cur.execute(
        "SELECT verification_id FROM verifications WHERE task_id = ?",
        (task_id,),
    )
    existing = cur.fetchone()
    if existing:
        # Update existing
        cur.execute(
            """
            UPDATE verifications
            SET verifier_id = ?, verification_status = ?, checks_passed = ?, checks_failed = ?, issues = ?, updated_at = ?
            WHERE task_id = ?
            """,
            (verifier_id, verification_status, checks_passed, checks_failed, json.dumps(issues), now, task_id),
        )
    else:
        # Insert new
        cur.execute(
            """
            INSERT INTO verifications
            (verification_id, task_id, verifier_id, verification_status, checks_passed, checks_failed, issues, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"verification-{uuid.uuid4().hex[:8]}",
                task_id,
                verifier_id,
                verification_status,
                checks_passed,
                checks_failed,
                json.dumps(issues),
                now,
                now,
            ),
        )
    # Update task status based on verification
    if verification_status == "verified":
        cur.execute(
            "UPDATE tasks SET status = 'COMPLETED', updated_at = ? WHERE task_id = ?",
            (now, task_id),
        )
    conn.commit()
    return True


def get_verification(conn: sqlite3.Connection, task_id: str) -> dict | None:
    """Get verification record for a task."""
    cur = conn.cursor()
    cur.execute(
        "SELECT verification_id, verifier_id, verification_status, checks_passed, checks_failed, issues, created_at, updated_at FROM verifications WHERE task_id = ?",
        (task_id,),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return {
        "verification_id": row[0],
        "verifier_id": row[1],
        "verification_status": row[2],
        "checks_passed": row[3],
        "checks_failed": row[4],
        "issues": json.loads(row[5]) if row[5] else [],
        "created_at": row[6],
        "updated_at": row[7],
    }


def get_verified_task_result(conn: sqlite3.Connection, task_id: str) -> dict | None:
    """Get task result only if verification passed."""
    verification = get_verification(conn, task_id)
    if verification is None or verification["verification_status"] != "verified":
        return None
    return get_task_result(conn, task_id)


def get_agent_permissions(conn: sqlite3.Connection, agent_id: str) -> list[str]:
    """Return all permissions registered for an agent."""
    cur = conn.cursor()
    cur.execute(
        "SELECT permission FROM agent_permissions WHERE agent_id = ?",
        (agent_id,),
    )
    return [row[0] for row in cur.fetchall()]


def check_agent_permission(conn: sqlite3.Connection, agent_id: str, required_permission: str) -> bool:
    """Check if an agent has the required permission.

    Returns True if the agent has the permission, False otherwise.
    """
    permissions = get_agent_permissions(conn, agent_id)
    return required_permission in permissions


def record_reputation_event(conn: sqlite3.Connection, event_id: str, agent_id: str,
                            task_id: str = None, previous_reputation: int = None,
                            change_amount: int = None, new_reputation: int = None,
                            reason: str = None, related_verification_id: str = None) -> bool:
    """Record a reputation change event in the audit trail.

    Args:
        conn: Database connection
        event_id: Unique event identifier
        agent_id: The agent whose reputation changed
        task_id: Optional task ID related to the change
        previous_reputation: Reputation before the change
        change_amount: Amount added/subtracted (can be negative)
        new_reputation: Reputation after the change
        reason: Human-readable reason for the change
        related_verification_id: Optional verification ID related to the change

    Returns:
        True if the event was recorded successfully
    """
    import uuid
    if event_id is None:
        event_id = f"reputation-event-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO reputation_events
        (event_id, agent_id, task_id, previous_reputation, change_amount, new_reputation,
         reason, related_verification_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (event_id, agent_id, task_id, previous_reputation, change_amount, new_reputation,
         reason, related_verification_id, now),
    )
    conn.commit()
    return True


def get_agent_status(conn: sqlite3.Connection, agent_id: str) -> str | None:
    """Return an agent's status if found, None if not found.

    Valid statuses: 'active', 'revoked', 'suspended'
    An active agent has status='active' (the default).
    """
    cur = conn.cursor()
    cur.execute(
        "SELECT status FROM agents WHERE agent_id = ?",
        (agent_id,),
    )
    row = cur.fetchone()
    return row[0] if row else None


def get_agent_by_id_with_status(conn: sqlite3.Connection, agent_id: str):
    """Return agent tuple including status for permission checking.

    Returns a tuple with all columns including status.
    """
    return get_agent_by_id(conn, agent_id)