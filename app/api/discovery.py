"""Agent Discovery API endpoints for AgentTrust Phase 4.

Endpoints:
- POST /api/v1/discovery/search - Discover agents for a task type
- GET /api/v1/discovery/agents/{agent_id}/capabilities - Retrieve an agent's capabilities
- GET /api/v1/discovery/eligible - Retrieve eligible agents and their rankings
- POST /api/v1/discovery/best - Request the best eligible agent for a task
"""
from fastapi import APIRouter, HTTPException, status, Depends, Request, Header
from pydantic import BaseModel
from typing import Optional, List

from app.services.discovery import (
    discover_agents,
    select_best_agent,
    assign_task_to_best_agent,
    _check_eligibility,
)
from app.core.authentication import (
    HEADER_AGENT_ID,
    HEADER_TIMESTAMP,
    HEADER_NONCE,
    HEADER_SIGNATURE,
    verify_request_authenticity,
    compute_body_hash,
    build_canonical_message,
    sign_request,
)
from app.database.db import managed_conn
from app.database.models import create_tables, get_agent_by_id, get_agent_capabilities, get_agent_permissions, check_agent_permission
from app.api.agents import get_authenticated_agent


router = APIRouter(prefix="/api/v1/discovery", tags=["discovery"])


class DiscoverySearchRequest(BaseModel):
    required_capabilities: Optional[List[str]] = None
    required_permissions: Optional[List[str]] = None


class AgentCapabilityResponse(BaseModel):
    agent_id: str
    capabilities: List[str]
    permissions: List[str]


@router.post("/search")
async def discovery_search(
    request: Request,
    payload: DiscoverySearchRequest,
    authenticated: dict = Depends(get_authenticated_agent),
) -> dict:
    """Discover agents for a task type.

    Queries all registered agents and returns a ranked list of eligible agents
    with scoring components (capability match, reputation, load factor).

    Requires authentication. The authenticated agent is returned for context.
    """
    with managed_conn() as conn:
        create_tables(conn)

    result = discover_agents(
        required_capabilities=payload.required_capabilities,
        required_permissions=payload.required_permissions,
    )

    return {
        "query": {
            "required_capabilities": payload.required_capabilities or [],
            "required_permissions": payload.required_permissions or [],
        },
        "ranking": result["ranking"],
        "total_eligible": result["total_eligible"],
        "total_queried": result["total_queried"],
    }


@router.get("/agents/{agent_id}/capabilities")
async def get_agent_capabilities_endpoint(
    agent_id: str,
    authenticated: dict = Depends(get_authenticated_agent),
) -> dict:
    """Retrieve an agent's registered capabilities and permissions."""
    with managed_conn() as conn:
        create_tables(conn)

    agent = get_agent_by_id(conn, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    capabilities = get_agent_capabilities(conn, agent_id)
    permissions = get_agent_permissions(conn, agent_id)
    status = get_agent_status(conn, agent_id)
    identity_status = agent[6]

    return {
        "agent_id": agent_id,
        "agent_name": agent[1],
        "capabilities": capabilities,
        "permissions": permissions,
        "status": status,
        "identity_status": identity_status,
    }


@router.get("/eligible")
async def get_eligible_agents(
    request: Request,
    authenticated: dict = Depends(get_authenticated_agent),
) -> dict:
    """Retrieve eligible agents and their rankings for the current task context.

    This endpoint checks the authenticated agent's capabilities and permissions
    and returns a discovery ranking. In a full implementation, this would query
    tasks associated with the authenticated agent.
    """
    # For now, return all agents with their eligibility status
    # In a production system, this would be tied to a specific task type
    from app.services.discovery import discover_agents

    result = discover_agents()

    eligible = [a for a in result["ranking"] if a["eligibility_status"] == "eligible"]
    ineligible = [a for a in result["ranking"] if a["eligibility_status"] == "ineligible"]

    return {
        "total_eligible": len(eligible),
        "total_queried": result["total_queried"],
        "eligible_agents": eligible,
        "ineligible_agents": ineligible,
        "scoring_formula": "Score = 0.60*capability_match + 0.30*reputation_normalized + 0.10*load_factor",
    }


@router.post("/best")
async def get_best_agent(
    request: Request,
    payload: DiscoverySearchRequest,
    authenticated: dict = Depends(get_authenticated_agent),
) -> dict:
    """Request the best eligible agent for a task.

    Uses the discovery engine to find and select the highest-ranked eligible agent.
    Returns the selected agent along with the full ranking and scoring evidence.
    """
    result = select_best_agent(
        required_capabilities=payload.required_capabilities,
        required_permissions=payload.required_permissions,
    )

    selected_agent = result["selected_agent"]

    if selected_agent is None or selected_agent.get("agent_id") is None:
        return {
            "selected_agent": None,
            "no_eligible_agent": True,
            "reason": "no_eligible_agent_found",
            "full_ranking": result["full_ranking"],
            "explanation": (
                f"No eligible agents found for the specified requirements. "
                f"Queried {result['total_queried']} agents."
            ),
        }

    return {
        "selected_agent": {
            "agent_id": selected_agent["agent_id"],
            "agent_name": selected_agent["agent_name"],
            "capability_match": selected_agent["capability_match"],
            "reputation_component": selected_agent["reputation_component"],
            "load_component": selected_agent["load_component"],
            "final_score": selected_agent["final_score"],
        },
        "no_eligible_agent": False,
        "full_ranking": result["full_ranking"],
        "selection_method": result.get("selection_method", "discovery_engine"),
        "scoring_evidence": {
            "formula": "0.60*capability_match + 0.30*reputation_normalized + 0.10*load_factor",
            "capability_match": selected_agent["capability_match"],
            "reputation_normalized": selected_agent["reputation_component"],
            "load_factor": selected_agent["load_component"],
        },
    }


@router.post("/assign-best")
async def assign_best_agent(
    request: Request,
    payload: DiscoverySearchRequest,
    authenticated: dict = Depends(get_authenticated_agent),
) -> dict:
    """Assign the best eligible agent to a task.

    This integrates discovery with the existing task lifecycle:
    1. Discover eligible agents and calculate scores
    2. Rank eligible agents
    3. Select the highest-ranked eligible agent
    4. Assign the task
    5. Record the decision and scoring evidence
    """
    result = assign_task_to_best_agent()

    if not result["assignment_successful"]:
        return result

    return {
        "assignment_successful": True,
        "task_id": result["task_id"],
        "assigned_agent_id": result["assigned_agent_id"],
        "assigned_agent_name": result["assigned_agent_name"],
        "final_score": result["final_score"],
        "reason": result["reason"],
        "ranking_summary": result["ranking_summary"],
        "scoring_evidence": result["scoring_evidence"],
    }


def get_authenticated_agent(
    request: Request,
    x_agent_id: str = Header(None, alias=HEADER_AGENT_ID),
    x_timestamp: str = Header(None, alias=HEADER_TIMESTAMP),
    x_nonce: str = Header(None, alias=HEADER_NONCE),
    x_signature: str = Header(None, alias=HEADER_SIGNATURE),
) -> dict:
    """Dependency that authenticates a request and returns the agent's identity.

    Adapted from app.api.agents.get_authenticated_agent for use in discovery endpoints.
    """
    if not x_agent_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Agent-ID header",
        )

    agent_id = x_agent_id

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

        public_key_pem = agent[3]

        method = request.method.upper()
        path = request.url.path

        # Get raw request body
        body = request.body() if hasattr(request, 'body') else b""
        if body is None:
            body = b""

        body_hash = compute_body_hash(body)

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

        # Update identity status from pending to verified on first success
        if agent[6] == "pending":
            _update_identity_status(conn, agent_id, "verified")

        # Update last_seen_at
        now = datetime.now(timezone.utc).isoformat()
        _update_last_seen(conn, agent_id, now)

    return {"agent_id": agent_id, "public_key_pem": public_key_pem}
