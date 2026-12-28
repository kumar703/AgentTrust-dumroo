"""Agent registration and profile API endpoints for AgentTrust."""

import uuid
import logging
from datetime import datetime, timezone
from typing import Optional, Annotated

from fastapi import APIRouter, HTTPException, status, Depends, Request, Header
from pydantic import BaseModel

from app.database.db import managed_conn
from app.database.models import (
    create_tables,
    get_all_agents,
    get_agent_by_id,
    get_agent_by_public_key,
    get_agent_status,
    insert_nonce,
    update_identity_status,
    update_last_seen,
    prune_expired_nonces,
    check_agent_permission,
)
from app.core.authentication import (
    HEADER_AGENT_ID,
    HEADER_TIMESTAMP,
    HEADER_NONCE,
    HEADER_SIGNATURE,
    verify_request_authenticity,
    compute_body_hash,
    build_canonical_message,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])


class AgentRegisterRequest(BaseModel):
    name: str
    owner_id: str
    public_key_pem: str
    capabilities: list[str] = []
    permissions: list[str] = []
    version: str = "1.0.0"


@router.post("/register")
def register_agent(payload: AgentRegisterRequest):
    """Register a new agent with AgentTrust.

    - Generates a unique agent_id.
    - Stores the public key.
    - Stores capabilities and permissions.
    - Initializes reputation to 50.
    - Sets identity_status to pending.
    - Sets status to active.
    - Records AGENT_REGISTERED in audit log.
    - Rejects duplicate public keys.
    """
    with managed_conn() as conn:
        create_tables(conn)

    # Check for duplicate public key
    with managed_conn() as conn:
        existing = get_agent_by_public_key(conn, payload.public_key_pem)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An agent with this public key is already registered.",
            )

    agent_id = f"agent-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    reputation = 50
    identity_status = "pending"
    status_val = "active"

    with managed_conn() as conn:
        create_tables(conn)
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO agents
            (agent_id, name, owner_id, public_key_pem, version,
             reputation, identity_status, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                agent_id,
                payload.name,
                payload.owner_id,
                payload.public_key_pem,
                payload.version,
                reputation,
                identity_status,
                status_val,
                now,
                now,
            ),
        )

        for cap in payload.capabilities:
            cur.execute(
                "INSERT INTO agent_capabilities (agent_id, capability) VALUES (?, ?)",
                (agent_id, cap),
            )

        for perm in payload.permissions:
            cur.execute(
                "INSERT INTO agent_permissions (agent_id, permission) VALUES (?, ?)",
                (agent_id, perm),
            )

        cur.execute(
            """
            INSERT INTO audit_logs
            (event_id, actor_id, event_type, task_id, timestamp, result, details)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"event-{uuid.uuid4().hex[:8]}",
                agent_id,
                "AGENT_REGISTERED",
                None,
                now,
                "SUCCESS",
                f"Agent {payload.name} ({agent_id}) registered with capabilities: {payload.capabilities} and permissions: {payload.permissions}",
            ),
        )

    return {
        "agent_id": agent_id,
        "name": payload.name,
        "owner_id": payload.owner_id,
        "reputation": reputation,
        "identity_status": identity_status,
        "status": status_val,
        "version": payload.version,
    }


@router.get("")
def list_agents():
    """List all registered agents with basic profiles."""
    with managed_conn() as conn:
        create_tables(conn)
        agents = get_all_agents(conn)
    return [{"agent_id": a[0], "name": a[1], "reputation": a[2], "status": a[3]} for a in agents]


@router.get("/{agent_id}")
def get_agent(agent_id: str):
    """Get a specific agent's profile by ID."""
    with managed_conn() as conn:
        create_tables(conn)
        agent = get_agent_by_id(conn, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    # Columns: agent_id, name, owner_id, public_key_pem, version, reputation,
    #          identity_status, status, last_seen_at, created_at, updated_at
    return {
        "agent_id": agent[0],
        "name": agent[1],
        "owner_id": agent[2],
        "public_key_pem": agent[3],
        "version": agent[4],
        "reputation": agent[5],
        "identity_status": agent[6],
        "status": agent[7],
        "last_seen_at": agent[8],
        "created_at": agent[9],
        "updated_at": agent[10],
    }


async def get_authenticated_agent(
    request: Request,
    x_agent_id: str = Header(None, alias=HEADER_AGENT_ID),
    x_timestamp: str = Header(None, alias=HEADER_TIMESTAMP),
    x_nonce: str = Header(None, alias=HEADER_NONCE),
    x_signature: str = Header(None, alias=HEADER_SIGNATURE),
) -> dict:
    """Dependency that authenticates a request and returns the agent's identity.

    Performs these checks in order:
    1. Reads agent ID from X-Agent-ID header
    2. Retrieves registered public key and confirms agent exists
    3. Rejects revoked or suspended agents
    4. Validates timestamp (5-minute window)
    5. Validates nonce (replay protection)
    6. Verifies body hash
    7. Verifies Ed25519 signature
    8. Updates identity status from pending to verified on first success
    9. Updates last_seen_at

    Returns:
        dict with agent_id and public_key_pem

    Raises:
        HTTPException(401) if authentication fails
    """
    # 1. Read agent ID from header
    if not x_agent_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Agent-ID header",
        )

    agent_id = x_agent_id

    # 2-9. Use a single connection throughout all checks
    from app.database.models import get_agent_by_id as _get_agent_by_id
    from app.database.models import get_agent_status as _get_agent_status
    from app.database.models import update_identity_status as _update_identity_status
    from app.database.models import update_last_seen as _update_last_seen

    with managed_conn() as conn:
        create_tables(conn)
        agent = _get_agent_by_id(conn, agent_id)

        if agent is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unknown agent ID",
            )

        agent_status = _get_agent_status(conn, agent_id)

        if agent_status in ("revoked", "suspended"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Agent {agent_id} is {agent_status}",
            )

        public_key_pem = agent[3]  # public_key_pem is column 3 after name, owner_id

        # 4-7. Validate timestamp, nonce, body hash, and signature
        method = request.method.upper()
        path = request.url.path

        # Get raw request body - need to read it before it's consumed
        body = await request.body()

        body_hash = compute_body_hash(body)

        # Verify the full authentication
        from app.core.authentication import verify_request_authenticity

        if not verify_request_authenticity(
            public_key_pem=public_key_pem,
            agent_id=agent_id,
            timestamp=x_timestamp or "",
            nonce=x_nonce or "",
            signature_b64=x_signature or "",
            method=method,
            path=path,
            body=body,
            max_timestamp_age_seconds=300,
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication",
            )

        # 8. Update identity status from pending to verified on first success
        if agent[6] == "pending":  # identity_status is column 6
            _update_identity_status(conn, agent_id, "verified")

        # 9. Update last_seen_at
        now = datetime.now(timezone.utc).isoformat()
        _update_last_seen(conn, agent_id, now)

    return {"agent_id": agent_id, "public_key_pem": public_key_pem}


def check_permission(
    required_permission: str,
) -> callable:
    """Dependency factory that checks if an agent has the required permission.

    Usage: @router.post("/some-endpoint", dependencies=[Depends(check_permission("permission_name"))])

    Args:
        required_permission: The permission string to check for

    Returns:
        A dependency that raises HTTP 403 if the agent lacks the permission
    """
    def dependency(
        authenticated: dict = Depends(get_authenticated_agent),
    ) -> dict:
        with managed_conn() as conn:
            create_tables(conn)
            has_permission = check_agent_permission(conn, authenticated["agent_id"], required_permission)

            if not has_permission:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Agent {authenticated['agent_id']} lacks permission '{required_permission}'",
                )

        return authenticated

    return dependency


@router.post("/{agent_id}/heartbeat")
async def agent_heartbeat(
    agent_id: str,
    authenticated: dict = Depends(get_authenticated_agent),
) -> dict:
    """Agent heartbeat endpoint.

    Requires a valid signed request.
    Confirms the authenticated identity matches the URL agent ID.
    Updates last_seen_at.
    Returns agent identity and operational status.
    Records the heartbeat in an appropriate way without unnecessarily flooding audit logs.
    """
    # Verify the URL agent ID matches the authenticated agent
    if authenticated["agent_id"] != agent_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Agent ID mismatch",
        )

    with managed_conn() as conn:
        create_tables(conn)

    now = datetime.now(timezone.utc).isoformat()

    with managed_conn() as conn:
        create_tables(conn)
        from app.database.models import update_last_seen as _update_last_seen
        _update_last_seen(conn, agent_id, now)

    # Fetch updated agent info
    from app.database.models import get_agent_by_id
    agent = get_agent_by_id(managed_conn(), agent_id)

    return {
        "agent_id": agent[0],
        "name": agent[1],
        "status": agent[7],
        "identity_status": agent[6],
        "last_seen_at": agent[8],
        "message": "Heartbeat recorded successfully",
    }


def make_permission_dependency(required_permission: str) -> callable:
    """Create a permission-checking dependency for the given permission."""
    async def dependency(
        authenticated: dict = Depends(get_authenticated_agent),
    ) -> dict:
        with managed_conn() as conn:
            create_tables(conn)
            has_permission = check_agent_permission(conn, authenticated["agent_id"], required_permission)
            if not has_permission:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Agent {authenticated['agent_id']} lacks permission '{required_permission}'",
                )
        return authenticated
    return dependency


@router.post("/{agent_id}/perform-task")
async def perform_task(
    agent_id: str,
    authenticated: dict = Depends(make_permission_dependency("execute_tasks")),
) -> dict:
    """Perform a task requiring a specific permission.

    The agent must have the required_permission to access this endpoint.
    Authentication alone does not grant authorization.
    """
    return {
        "agent_id": authenticated["agent_id"],
        "message": f"Task executed with permission: execute_tasks",
        "result": "Task completed successfully",
    }


@router.post("/perform-task")
async def perform_task_test(
    authenticated: dict = Depends(check_permission("execute_tasks")),
) -> dict:
    """Test endpoint for permission checking without requiring agent_id in path.

    This is a test-only endpoint that uses check_permission dependency
    to verify permissions without needing the agent_id in the URL path.
    """
    return {
        "agent_id": authenticated["agent_id"],
        "message": f"Task executed with permission: execute_tasks",
        "result": "Task completed successfully",
    }


@router.post("/search")
async def search_endpoint(
    authenticated: dict = Depends(get_authenticated_agent),
) -> dict:
    """Search endpoint for authentication testing."""
    return {
        "agent_id": authenticated["agent_id"],
        "message": "Search executed successfully",
    }