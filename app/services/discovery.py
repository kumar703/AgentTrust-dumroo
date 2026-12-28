"""Agent Discovery Engine for AgentTrust Phase 4.

Implements capability-based agent discovery, eligibility checking,
and intelligent task assignment using the scoring formula:
  Score = (0.60 × capability_match) + (0.30 × reputation_normalized) + (0.10 × load_factor)
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.database.db import managed_conn
from app.database.models import (
    create_tables,
    get_agent_by_id,
    get_agent_capabilities,
    get_agent_permissions,
    get_agent_status,
    get_all_agents,
    create_task,
    assign_task,
    get_task,
    get_all_task_assignments,
    submit_task_result,
    submit_task_failure,
    cancel_task,
    get_verification,
    update_verification,
)


# ---------------------------------------------------------------------------
# Scoring formula constants (from MASTER_BLUEPRINT.md §7.2)
# ---------------------------------------------------------------------------
CAPABILITY_WEIGHT = 0.60
REPUTATION_WEIGHT = 0.30
LOAD_WEIGHT = 0.10

# Minimum reputation to consider an agent (prevents zero-reputation agents from
# being selected unless they have perfect capability match and zero load)
MIN_REPUTATION_FOR_CONSIDERATION = 0


def _normalize_reputation(reputation: int) -> float:
    """Normalize reputation from 0–100 scale to 0–1 scale.

    The existing reputation scale is 0–100 (see models.py: reputation INTEGER NOT NULL DEFAULT 50).
    """
    return max(0.0, min(1.0, reputation / 100.0))


def _compute_capability_match(agent_capabilities: List[str], required_capabilities: Optional[List[str]]) -> Tuple[float, str]:
    """Compute capability match ratio and detailed explanation.

    Capability match = proportion of required capabilities the agent supports.

    If required_capabilities is None or empty, capability_match = 1.0 (no constraints).
    If the agent has no capabilities registered, match is 0.0 unless there are no
    requirements (then 1.0).

    Returns:
        (match_ratio: float in [0,1], explanation: str)
    """
    if not required_capabilities:
        return 1.0, "No capability requirements; match is 1.0"

    if not agent_capabilities:
        return 0.0, "Agent has no capabilities registered"

    required_set = set(required_capabilities)
    agent_set = set(agent_capabilities)
    covered = required_set & agent_set
    missing = required_set - agent_set

    if not required_set:
        return 1.0, "No capability requirements; match is 1.0"

    match_ratio = len(covered) / len(required_set) if required_set else 0.0

    # Build explanation
    if match_ratio == 1.0:
        return 1.0, f"Agent covers all {len(required_set)} required capabilities"
    else:
        missing_list = sorted(missing)
        return match_ratio, f"Agent covers {len(covered)}/{len(required_set)} capabilities; missing: {missing_list}"


def _compute_load_factor(agent_id: str, active_tasks: int = -1, max_capacity: int = 3) -> Tuple[float, str]:
    """Compute load factor representing available capacity on a 0–1 scale.

    Load factor = available_capacity / max_capacity, normalized to [0, 1].
    - 1.0 = no active tasks (full available capacity)
    - 0.0 = at/over capacity (no available capacity)

    We count active (RUNNING or ASSIGNED but not yet started) tasks assigned to the agent.
    The maximum capacity is defined per agent; for now we use a default of 3 active tasks
    as the soft limit before an agent is considered overloaded.

    Parameters:
        agent_id: The agent to check load for
        active_tasks: Number of active tasks the agent currently has (-1 to query DB, used by tests)
        max_capacity: Maximum tasks the agent can handle before overload (default 3 per blueprint)
    """
    with managed_conn() as conn:
        create_tables(conn)

        # Use the provided active_tasks count if available (for test compatibility),
        # otherwise query the database
        if active_tasks < 0:
            # Count active tasks assigned to this agent
            # Active statuses: ASSIGNED, RUNNING
            cur = conn.cursor()
            cur.execute(
                "SELECT COUNT(*) FROM task_assignments WHERE agent_id = ? AND task_id IN "
                "(SELECT task_id FROM tasks WHERE status IN ('ASSIGNED', 'RUNNING'))",
                (agent_id,),
            )
            count = cur.fetchone()[0]
        else:
            count = active_tasks

        max_c = max_capacity if max_capacity > 0 else 3

        # If the agent already has `max_capacity` or more active tasks, load factor = 0.0
        if count >= max_c:
            return 0.0, f"Agent has {count} active tasks (max {max_c}); no capacity available"

        # Available capacity: (max_capacity - active_count) / max_capacity
        available = max_c - count
        load_factor = available / max_c
        return load_factor, f"Agent has {count}/{max_c} active tasks; load factor = {load_factor:.2f}"


def _check_eligibility(
    agent_id: str,
    required_capabilities: Optional[List[str]],
    required_permissions: Optional[List[str]] = None,
) -> Tuple[bool, str]:
    """Check whether an agent is eligible for a task.

    All conditions must be true, or the agent is excluded.

    Returns:
        (is_eligible: bool, exclusion_reason: str or empty if eligible)
    """
    with managed_conn() as conn:
        create_tables(conn)

        # 1. Agent exists
        agent = get_agent_by_id(conn, agent_id)
        if agent is None:
            return False, "Agent does not exist"

        # 2. Agent is active (not suspended or revoked)
        status = get_agent_status(conn, agent_id)
        if status not in ("active",):
            return False, f"Agent is {status}; not eligible"

        # 3. Agent is verified
        identity_status = agent[6]  # identity_status is column 6
        if identity_status != "verified":
            return False, f"Agent identity status is {identity_status}; not verified"

        # 4. Agent has the required capability
        agent_caps = get_agent_capabilities(conn, agent_id)
        if required_capabilities:
            required_set = set(required_capabilities)
            agent_set = set(agent_caps)
            if not required_set.issubset(agent_set):
                missing = required_set - agent_set
                return False, f"Agent missing required capabilities: {sorted(missing)}"

        # 5. Agent has the required permissions
        if required_permissions:
            for perm in required_permissions:
                if not check_agent_permission(conn, agent_id, perm):
                    return False, f"Agent missing required permission: '{perm}'"

        # 6. Agent has available workload capacity
        _load_factor, load_reason = _compute_load_factor(agent_id)
        # If load factor is 0.0, agent is overloaded
        if _load_factor == 0.0:
            return False, f"Agent overloaded: {load_reason}"

        return True, ""


def discover_agents(
    required_capabilities: Optional[List[str]] = None,
    required_permissions: Optional[List[str]] = None,
    exclude_assigned_tasks: bool = True,
) -> Dict[str, Any]:
    """Discover and rank eligible agents for a task type.

    This is the core discovery engine that:
    1. Queries all registered agents
    2. Checks eligibility for each agent
    3. Computes scoring components (capability match, reputation, load factor)
    4. Ranks eligible agents by final score
    5. Returns a transparent ranking with all components

    Returns a dict with:
        - ranking: list of agent dicts sorted by final score (highest first)
        - total_eligible: count of eligible agents
        - total_queried: total agents queried
        - task_capabilities: the required capabilities used for matching
        - task_permissions: the required permissions used for filtering
    """
    with managed_conn() as conn:
        create_tables(conn)

        all_agents = get_all_agents(conn)
    total_queried = len(all_agents)

    # Collect eligibility and scoring data for each agent
    agent_scores: List[Dict[str, Any]] = []

    for agent_row in all_agents:
        agent_id = agent_row[0]  # agent_id is column 0
        agent_name = agent_row[1]  # name is column 1
        reputation = agent_row[2]  # reputation is column 2 (out of 4: agent_id, name, reputation, status)

        # 1. Check eligibility
        is_eligible, exclusion_reason = _check_eligibility(
            agent_id=agent_id,
            required_capabilities=required_capabilities,
            required_permissions=required_permissions,
        )

        if not is_eligible:
            # Record ineligible agent with reason
            agent_scores.append({
                "agent_id": agent_id,
                "agent_name": agent_name,
                "capability_match": 0.0,
                "reputation_component": _normalize_reputation(reputation) if reputation else 0.0,
                "load_component": 0.0,
                "final_score": 0.0,
                "eligibility_status": "ineligible",
                "exclusion_reason": exclusion_reason,
            })
            continue

        # 2. Compute capability match
        capability_match, cap_detail = _compute_capability_match(
            get_agent_capabilities(conn, agent_id),
            required_capabilities,
        )

        # 3. Compute reputation component (normalized 0-1)
        reputation_component = _normalize_reputation(reputation)

        # 4. Compute load factor
        load_factor, load_detail = _compute_load_factor(agent_id)

        # 5. Compute final score using the approved formula
        final_score = (
            CAPABILITY_WEIGHT * capability_match
            + REPUTATION_WEIGHT * reputation_component
            + LOAD_WEIGHT * load_factor
        )

        agent_scores.append({
            "agent_id": agent_id,
            "agent_name": agent_name,
            "capability_match": round(capability_match, 4),
            "reputation_component": round(reputation_component, 4),
            "load_component": round(load_factor, 4),
            "final_score": round(final_score, 4),
            "eligibility_status": "eligible",
            "exclusion_reason": "",
            "capability_match_detail": cap_detail,
            "load_detail": load_detail,
        })

    # Sort: eligible agents first (by final_score descending), then ineligible
    eligible = [a for a in agent_scores if a["eligibility_status"] == "eligible"]
    ineligible = [a for a in agent_scores if a["eligibility_status"] == "ineligible"]
    eligible.sort(key=lambda x: x["final_score"], reverse=True)
    ineligible.sort(key=lambda x: x["final_score"], reverse=True)
    ranking = eligible + ineligible

    return {
        "ranking": ranking,
        "total_eligible": len(eligible),
        "total_queried": total_queried,
        "task_capabilities": required_capabilities or [],
        "task_permissions": required_permissions or [],
    }


def select_best_agent(
    required_capabilities: Optional[List[str]] = None,
    required_permissions: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Select the highest-ranked eligible agent for a task.

    Returns the selected agent dict or None if no eligible agent exists.
    Also returns the full ranking for audit purposes.
    """
    result = discover_agents(
        required_capabilities=required_capabilities,
        required_permissions=required_permissions,
    )

    # Find the first eligible agent
    for agent in result["ranking"]:
        if agent["eligibility_status"] == "eligible":
            return {
                "selected_agent": agent,
                "full_ranking": result["ranking"],
                "selection_method": "discovery_engine_highest_score",
            }

    # No eligible agent
    return {
        "selected_agent": None,
        "full_ranking": result["ranking"],
        "selection_method": "discovery_engine_highest_score",
        "reason": "no_eligible_agent",
    }


def assign_task_to_best_agent(
    task_id: str,
    required_capabilities: Optional[List[str]] = None,
    required_permissions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Attempt to discover and assign the best agent to a task.

    Workflow:
    1. Discover eligible agents and rank them
    2. Select the highest-ranked eligible agent
    3. Assign the task to that agent
    4. Record the decision and scoring evidence in audit log
    5. Return the assignment result

    Returns dict with assignment outcome and scoring evidence.
    """
    from app.database.models import get_task as _get_task

    # Step 1: Discover eligible agents
    discovery_result = discover_agents(
        required_capabilities=required_capabilities,
        required_permissions=required_permissions,
    )

    # Step 2: Select the highest-ranked eligible agent
    selection = select_best_agent(
        required_capabilities=required_capabilities,
        required_permissions=required_permissions,
    )

    selected_agent = selection["selected_agent"]

    if selected_agent is None or selected_agent["agent_id"] is None:
        # No eligible agent - leave task queued with meaningful explanation
        return {
            "assignment_successful": False,
            "task_id": task_id,
            "reason": "no_eligible_agent",
            "explanation": (
                f"No eligible agents found for task requiring "
                f"capabilities={required_capabilities}, "
                f"permissions={required_permissions}. "
                f"Queried {discovery_result['total_queried']} agents, "
                f"{discovery_result['total_eligible']} eligible."
            ),
            "ranking_summary": [
                {
                    "agent_id": a["agent_id"],
                    "agent_name": a["agent_name"],
                    "score": a["final_score"],
                    "eligible": a["eligibility_status"] == "eligible",
                    "reason": a.get("exclusion_reason", ""),
                }
                for a in discovery_result["ranking"]
            ],
        }

    agent_id = selected_agent["agent_id"]

    # Step 3: Assign the task using existing infrastructure
    # First check if task already has an assignment
    with managed_conn() as conn:
        create_tables(conn)
        existing_assignment = get_all_task_assignments(conn)
        for assignment in existing_assignment:
            if assignment["task_id"] == task_id:
                # Task already assigned
                return {
                    "assignment_successful": False,
                    "task_id": task_id,
                    "reason": "duplicate_assignment",
                    "existing_assignee": assignment.get("agent_id"),
                }

    # Step 4: Assign the task
    assignment_success = assign_task(conn, task_id, agent_id)

    if not assignment_success:
        return {
            "assignment_successful": False,
            "task_id": task_id,
            "reason": "assignment_failed",
            "explanation": f"Failed to assign task {task_id} to agent {agent_id}",
        }

    # Step 5: Mark task as RUNNING
    from app.database.models import update_task_status
    update_task_status(conn, task_id, "RUNNING")

    # Step 6: Record the decision and scoring evidence in audit log
    now = datetime.now(timezone.utc).isoformat()
    audit_details = {
        "selection_method": selection["selection_method"],
        "final_score": selected_agent["final_score"],
        "capability_match": selected_agent["capability_match"],
        "reputation_component": selected_agent["reputation_component"],
        "load_component": selected_agent["load_component"],
        "capability_match_detail": selected_agent.get("capability_match_detail", ""),
        "load_detail": selected_agent.get("load_detail", ""),
        "ranked_candidates": [
            {
                "agent_id": a["agent_id"],
                "agent_name": a["agent_name"],
                "score": a["final_score"],
                "capability_match": a["capability_match"],
                "reputation": a["reputation_component"],
                "load": a["load_component"],
                "eligible": a["eligibility_status"] == "eligible",
                "exclusion_reason": a.get("exclusion_reason", ""),
            }
            for a in selection["full_ranking"]
        ],
    }

    with managed_conn() as conn:
        create_tables(conn)
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO audit_logs
            (event_id, actor_id, event_type, task_id, timestamp, result, details)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"event-{uuid.uuid4().hex[:8]}",
                agent_id,
                "TASK_ASSIGNED",
                task_id,
                now,
                "SUCCESS",
                json.dumps(audit_details),
            ),
        )
        conn.commit()

    return {
        "assignment_successful": True,
        "task_id": task_id,
        "assigned_agent_id": agent_id,
        "assigned_agent_name": selected_agent["agent_name"],
        "final_score": selected_agent["final_score"],
        "reason": "automatic_selection",
        "ranking_summary": [
            {
                "agent_id": a["agent_id"],
                "agent_name": a["agent_name"],
                "score": a["final_score"],
                "eligible": a["eligibility_status"] == "eligible",
                "reason": a.get("exclusion_reason", ""),
            }
            for a in discovery_result["ranking"]
        ],
        "scoring_evidence": {
            "capability_match": selected_agent["capability_match"],
            "reputation_component": selected_agent["reputation_component"],
            "load_component": selected_agent["load_component"],
            "formula": "0.60*capability_match + 0.30*reputation_normalized + 0.10*load_factor",
        },
    }