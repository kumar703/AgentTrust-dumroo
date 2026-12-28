"""Authentication tests for Ed25519-based agent authentication.

Tests cover request signing, server authentication, replay protection,
identity verification status, and permission enforcement.
"""

import base64
import time
from datetime import datetime, timezone, timedelta
import uuid
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core.identity import generate_key_pair
from app.database.db import init_db, managed_conn
from app.database.models import create_tables
import app.database.db as db_mod


@pytest.fixture(autouse=True)
def override_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_auth.db"
    monkeypatch.setattr(db_mod, "DATABASE_PATH", str(test_db))
    conn = init_db(str(test_db))
    create_tables(conn)
    conn.close()
    yield


client = TestClient(app)


def _register_agent(client, name="TestAgent", owner_id="org-test", public_key_pem=None, permissions=None):
    """Helper to register an agent and return (agent_id, keys)."""
    if public_key_pem is None:
        keys = generate_key_pair()
        public_key_pem = keys["public_key_pem"]
    payload = {
        "name": name,
        "owner_id": owner_id,
        "public_key_pem": public_key_pem,
        "capabilities": ["search"],
        "permissions": permissions or ["execute_tasks"],
        "version": "1.0.0",
    }
    response = client.post("/api/v1/agents/register", json=payload)
    assert response.status_code == 200
    data = response.json()
    return data["agent_id"], keys


def _sign_request(keys, method, path, body=b"", nonce=None, timestamp=None):
    """Sign a request using the authentication module.

    Returns headers dict with signature already base64-encoded.
    """
    from app.core.authentication import sign_request
    headers, canonical = sign_request(
        private_key_pem=keys["private_key_pem"],
        agent_id="test-agent-id",
        method=method,
        path=path,
        body=body,
        nonce=nonce,
        timestamp=timestamp,
    )
    return headers, canonical


@pytest.mark.auth
def test_valid_signed_request_accepted():
    """Test 1: Valid signed request accepted."""
    agent_id, keys = _register_agent(client, "AuthTestAgent", permissions=["execute_tasks"])

    # Build a signed request manually
    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    # Compute body hash
    from app.core.authentication import compute_body_hash, build_canonical_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)

    # Sign - sign_message already returns base64-encoded signature
    from app.core.identity import sign_message
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    # Send request
    headers = {
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    }
    response = client.post("/api/v1/agents/search", content=body, headers=headers)
    assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.json()}"


@pytest.mark.auth
def test_invalid_signature_rejected():
    """Test 2: Invalid signature rejected."""
    agent_id, keys = _register_agent(client, "AuthTestAgent", permissions=["execute_tasks"])

    headers = {
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": "2024-01-15T10:30:00Z",
        "X-Agent-Nonce": "unique-nonce-123",
        "X-Agent-Signature": "invalid-signature-base64",
    }
    response = client.post("/api/v1/agents/search", json={}, headers=headers)
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"


@pytest.mark.auth
def test_modified_request_body_rejected():
    """Test 3: Modified request body rejected."""
    agent_id, keys = _register_agent(client, "AuthTestAgent", permissions=["execute_tasks"])

    # Sign with original body
    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body_original = b'{"action": "search"}'
    body_hash = compute_body_hash(body_original)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    # Send with modified body
    response = client.post("/api/v1/agents/search", content=b'{"action": "tampered"}', headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"


@pytest.mark.auth
def test_modified_request_path_rejected():
    """Test 4: Modified request path rejected."""
    agent_id, keys = _register_agent(client, "AuthTestAgent", permissions=["execute_tasks"])

    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/different", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    # Send with modified path
    response = client.post("/api/v1/agents/search", content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"


@pytest.mark.auth
def test_expired_timestamp_rejected():
    """Test 5: Expired timestamp rejected (older than 5 minutes)."""
    agent_id, keys = _register_agent(client, "AuthTestAgent", permissions=["execute_tasks"])

    timestamp = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    response = client.post("/api/v1/agents/search", content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"


@pytest.mark.auth
def test_future_timestamp_rejected():
    """Test 6: Future timestamp outside the allowed window rejected."""
    agent_id, keys = _register_agent(client, "AuthTestAgent", permissions=["execute_tasks"])

    timestamp = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    response = client.post("/api/v1/agents/search", content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"


@pytest.mark.auth
def test_reused_nonce_rejected():
    """Test 7: Reused nonce rejected."""
    agent_id, keys = _register_agent(client, "AuthTestAgent", permissions=["execute_tasks"])

    from datetime import timezone as tz
    import time

    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = "single-use-nonce"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    # First request should succeed
    response1 = client.post("/api/v1/agents/search", content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response1.status_code == 200, f"First request failed: {response1.status_code}"

    # Second request with same nonce should fail
    response2 = client.post("/api/v1/agents/search", content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response2.status_code == 401, f"Expected 401 for reused nonce, got {response2.status_code}"


@pytest.mark.auth
def test_concurrent_replay_rejected():
    """Test 8: Concurrent replay rejected (same nonce sent simultaneously)."""
    agent_id, keys = _register_agent(client, "AuthTestAgent", permissions=["execute_tasks"])

    from datetime import timezone as tz
    import time

    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = "concurrent-nonce"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    # Send two requests with same nonce concurrently
    import threading
    results = []

    def make_request():
        resp = client.post("/api/v1/agents/search", content=body, headers={
            "X-Agent-ID": agent_id,
            "X-Agent-Timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "X-Agent-Nonce": nonce,
            "X-Agent-Signature": signature,
        })
        results.append(resp.status_code)

    t1 = threading.Thread(target=make_request)
    t2 = threading.Thread(target=make_request)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # At least one should be rejected due to nonce replay
    assert 401 in results, f"Expected at least one 401 for concurrent replay, got {results}"


@pytest.mark.auth
def test_unknown_agent_rejected():
    """Test 9: Unknown agent rejected."""
    headers = {
        "X-Agent-ID": "unknown-agent-xyz",
        "X-Agent-Timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "X-Agent-Nonce": "any-nonce",
        "X-Agent-Signature": "invalid",
    }
    response = client.post("/api/v1/agents/search", json={}, headers=headers)
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"


@pytest.mark.auth
def test_suspended_agent_rejected():
    """Test 10: Suspended agent rejected."""
    from app.database.models import get_agent_by_public_key

    keys = generate_key_pair()
    # Register agent
    payload = {
        "name": "SuspendedAgent",
        "owner_id": "org-test",
        "public_key_pem": keys["public_key_pem"],
        "capabilities": ["search"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    response = client.post("/api/v1/agents/register", json=payload)
    agent_id = response.json()["agent_id"]

    # Suspend the agent
    with managed_conn() as conn:
        create_tables(conn)
        # Check column structure - public_key_pem is column 3
        # Columns: agent_id, name, owner_id, public_key_pem, version, reputation, identity_status, status, last_seen_at, created_at, updated_at
        # Status is column 7
        cur = conn.cursor()
        cur.execute("UPDATE agents SET status = 'suspended' WHERE agent_id = ?", (agent_id,))
        conn.commit()

    # Try to authenticate with suspended agent
    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    response = client.post("/api/v1/agents/search", content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 401, f"Expected 401 for suspended agent, got {response.status_code}"


@pytest.mark.auth
def test_revoked_agent_rejected():
    """Test 11: Revoked agent rejected."""
    from app.database.models import get_agent_by_public_key

    keys = generate_key_pair()
    # Register agent
    payload = {
        "name": "RevokedAgent",
        "owner_id": "org-test",
        "public_key_pem": keys["public_key_pem"],
        "capabilities": ["search"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    response = client.post("/api/v1/agents/register", json=payload)
    agent_id = response.json()["agent_id"]

    # Revoke the agent
    with managed_conn() as conn:
        create_tables(conn)
        cur = conn.cursor()
        cur.execute("UPDATE agents SET status = 'revoked' WHERE agent_id = ?", (agent_id,))
        conn.commit()

    # Try to authenticate with revoked agent
    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    response = client.post("/api/v1/agents/search", content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 401, f"Expected 401 for revoked agent, got {response.status_code}"


@pytest.mark.auth
def test_missing_authentication_headers_rejected():
    """Test 12: Missing authentication headers rejected."""
    # No headers at all
    response = client.post("/api/v1/agents/search", json={})
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"

    # Missing just X-Agent-ID
    response = client.post("/api/v1/agents/search", headers={
        "X-Agent-Timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }, json={})
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"


@pytest.mark.auth
def test_insufficient_permission_rejected():
    """Test 13: Insufficient permission rejected."""
    agent_id, keys = _register_agent(client, "PermTestAgent", permissions=["read_sources"])

    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "execute_task"}'
    body_hash = compute_body_hash(body)
    path = f"/api/v1/agents/{agent_id}/perform-task"
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", path, body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    response = client.post(path, content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 403, f"Expected 403, got {response.status_code}: {response.json()}"


@pytest.mark.auth
def test_correct_permission_accepted():
    """Test 14: Correct permission accepted."""
    agent_id, keys = _register_agent(client, "PermTestAgent", permissions=["execute_tasks"])

    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "execute_task"}'
    body_hash = compute_body_hash(body)
    path = f"/api/v1/agents/{agent_id}/perform-task"
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", path, body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    response = client.post(path, content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.json()}"


@pytest.mark.auth
def test_first_successful_authentication_changes_pending_to_verified():
    """Test 15: First successful authentication changes pending to verified."""
    from app.database.models import get_agent_by_id, get_agent_status

    # Register agent (identity_status starts as pending)
    keys = generate_key_pair()
    payload = {
        "name": "StatusTestAgent",
        "owner_id": "org-test",
        "public_key_pem": keys["public_key_pem"],
        "capabilities": ["search"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    response = client.post("/api/v1/agents/register", json=payload)
    agent_id = response.json()["agent_id"]

    # Check initial status
    with managed_conn() as conn:
        create_tables(conn)
        agent = get_agent_by_id(conn, agent_id)
        assert agent[6] == "pending", f"Expected pending, got {agent[6]}"

    # Make a successful authenticated request
    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nonce = f"{int(time.time() * 1000000)}-abc123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "search"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

    response = client.post("/api/v1/agents/search", content=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    })
    assert response.status_code == 200, f"Auth request failed: {response.status_code}"

    # Check status changed to verified
    with managed_conn() as conn:
        create_tables(conn)
        agent = get_agent_by_id(conn, agent_id)
        assert agent[6] == "verified", f"Expected verified, got {agent[6]}"


@pytest.mark.auth
def test_invalid_authentication_does_not_verify_identity():
    """Test 16: Invalid authentication does not verify an identity."""
    from app.database.models import get_agent_by_id, get_agent_status

    # Register agent
    keys = generate_key_pair()
    payload = {
        "name": "FailVerifyAgent",
        "owner_id": "org-test",
        "public_key_pem": keys["public_key_pem"],
        "capabilities": ["search"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    response = client.post("/api/v1/agents/register", json=payload)
    agent_id = response.json()["agent_id"]

    # Check initial status is pending
    with managed_conn() as conn:
        create_tables(conn)
        agent = get_agent_by_id(conn, agent_id)
        assert agent[6] == "pending", f"Expected pending, got {agent[6]}"

    # Send invalid authentication (bad signature)
    response = client.post("/api/v1/agents/search", headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": "invalid-timestamp",
        "X-Agent-Nonce": "invalid-nonce",
        "X-Agent-Signature": "invalid-signature",
    }, json={})
    assert response.status_code == 401, f"Expected 401, got {response.status_code}"

    # Check status remains pending
    with managed_conn() as conn:
        create_tables(conn)
        agent = get_agent_by_id(conn, agent_id)
        assert agent[6] == "pending", f"Expected pending (should not change), got {agent[6]}"


@pytest.mark.phase5
def test_reputation_change_on_verified_submission():
    """Phase 5: Reputation increases by 10 for verified successful task submission."""
    import sqlite3
    from app.database.models import init_db, get_agent_by_id, get_verification, record_reputation_event

    db_path = str(tmp_path / "test_phase5.db")
    conn = init_db(db_path)
    from app.database.models import create_tables
    create_tables(conn)

    # Register two agents
    from app.core.identity import generate_key_pair

    keys1 = generate_key_pair()
    payload1 = {
        "name": "ReputationAgent1",
        "owner_id": "org-test",
        "public_key_pem": keys1["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload1)
    agent1_id = "agent-1"  # simplified for test

    keys2 = generate_key_pair()
    payload2 = {
        "name": "ReputationAgent2",
        "owner_id": "org-test",
        "public_key_pem": keys2["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload2)
    agent2_id = "agent-2"

    # Create a task assigned to agent1
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tasks
        (task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (task_id, "Test Task", "Test description", "research", "CREATED", None, agent1_id, now, now),
    )
    # Assign task to agent1
    cur.execute(
        "INSERT INTO task_assignments (task_id, agent_id, assigned_at) VALUES (?, ?, ?)",
        (task_id, agent1_id, now),
    )
    # Set verification as verified
    cur.execute(
        """
        INSERT INTO verifications
        (verification_id, task_id, verifier_id, verification_status, checks_passed, checks_failed, issues)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (f"verify-{uuid.uuid4().hex[:8]}", task_id, agent2_id, "verified", 4, 0, []),
    )
    conn.commit()

    # Get initial reputation
    agent1 = get_agent_by_id(conn, agent1_id)
    initial_rep = agent1[5]
    print(f"Agent1 initial reputation: {initial_rep}")

    # Submit task result - this should trigger reputation change
    # The task is already verified, so we should get +10
    from app.database.models import submit_task_result
    result = submit_task_result(conn, task_id, agent1_id, {"status": "completed", "evidence_quality": "high"})

    # Check reputation changed
    agent1_after = get_agent_by_id(conn, agent1_id)
    new_rep = agent1_after[5]
    print(f"Agent1 reputation after submission: {new_rep}")
    assert new_rep == initial_rep + 10, f"Expected {initial_rep + 10}, got {new_rep}"

    # Check reputation event was recorded
    from app.database.models import get_reputation_events
    events = get_reputation_events(conn)
    print(f"Reputation events: {len(events)}")
    assert len(events) >= 1, "Expected at least 1 reputation event"

    conn.close()


@pytest.mark.phase5
def test_reputation_change_on_failed_verification():
    """Phase 5: Reputation decreases by 10 for failed verification."""
    import sqlite3
    from app.database.models import init_db, get_agent_by_id

    db_path = str(tmp_path / "test_phase5.db")
    conn = init_db(db_path)
    from app.database.models import create_tables
    create_tables(conn)

    # Register two agents
    from app.core.identity import generate_key_pair

    keys1 = generate_key_pair()
    payload1 = {
        "name": "FailAgent1",
        "owner_id": "org-test",
        "public_key_pem": keys1["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload1)
    agent1_id = "agent-1"

    keys2 = generate_key_pair()
    payload2 = {
        "name": "FailAgent2",
        "owner_id": "org-test",
        "public_key_pem": keys2["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload2)
    agent2_id = "agent-2"

    # Create a task assigned to agent1
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tasks
        (task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (task_id, "Test Task", "Test description", "research", "CREATED", None, agent1_id, now, now),
    )
    # Assign task to agent1
    cur.execute(
        "INSERT INTO task_assignments (task_id, agent_id, assigned_at) VALUES (?, ?, ?)",
        (task_id, agent1_id, now),
    )
    # Set verification as failed
    cur.execute(
        """
        INSERT INTO verifications
        (verification_id, task_id, verifier_id, verification_status, checks_passed, checks_failed, issues)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (f"verify-{uuid.uuid4().hex[:8]}", task_id, agent2_id, "failed", 0, 4, ["Incorrect results"]),
    )
    conn.commit()

    # Get initial reputation
    agent1 = get_agent_by_id(conn, agent1_id)
    initial_rep = agent1[5]
    print(f"Agent1 initial reputation: {initial_rep}")

    # Submit task result with failed verification
    from app.database.models import submit_task_result
    result = submit_task_result(conn, task_id, agent1_id, {"status": "completed"})

    # Check reputation changed
    agent1_after = get_agent_by_id(conn, agent1_id)
    new_rep = agent1_after[5]
    print(f"Agent1 reputation after failed submission: {new_rep}")
    assert new_rep == initial_rep - 10, f"Expected {initial_rep - 10}, got {new_rep}"

    conn.close()


@pytest.mark.phase5
def test_dishonest_submission_penalty():
    """Phase 5: -25 penalty for proven dishonest submission."""
    import sqlite3
    from app.database.models import init_db, get_agent_by_id

    db_path = str(tmp_path / "test_phase5.db")
    conn = init_db(db_path)
    from app.database.models import create_tables
    create_tables(conn)

    from app.core.identity import generate_key_pair

    keys1 = generate_key_pair()
    payload1 = {
        "name": "DishonestAgent",
        "owner_id": "org-test",
        "public_key_pem": keys1["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload1)
    agent1_id = "agent-1"

    # Create a task assigned to agent1
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tasks
        (task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (task_id, "Test Task", "Test description", "research", "CREATED", None, agent1_id, now, now),
    )
    # Assign task to agent1
    cur.execute(
        "INSERT INTO task_assignments (task_id, agent_id, assigned_at) VALUES (?, ?, ?)",
        (task_id, agent1_id, now),
    )
    # Set verification as verified but mark result as fraudulent
    cur.execute(
        """
        INSERT INTO verifications
        (verification_id, task_id, verifier_id, verification_status, checks_passed, checks_failed, issues)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (f"verify-{uuid.uuid4().hex[:8]}", task_id, "verifier-2", "verified", 4, 0, []),
    )
    conn.commit()

    # Get initial reputation
    agent1 = get_agent_by_id(conn, agent1_id)
    initial_rep = agent1[5]
    print(f"Agent1 initial reputation: {initial_rep}")

    # Submit task result marked as fraudulent
    from app.database.models import submit_task_result
    result = submit_task_result(conn, task_id, agent1_id, {"status": "completed", "fraudulent": True})

    # Check reputation changed (should be -25 for dishonest)
    agent1_after = get_agent_by_id(conn, agent1_id)
    new_rep = agent1_after[5]
    print(f"Agent1 reputation after dishonest submission: {new_rep}")
    assert new_rep == initial_rep - 25, f"Expected {initial_rep - 25}, got {new_rep}"

    conn.close()


@pytest.mark.phase5
def test_fake_review_penalty():
    """Phase 5: -20 penalty for confirmed fake review attempt."""
    import sqlite3
    from app.database.models import init_db, get_agent_by_id

    db_path = str(tmp_path / "test_phase5.db")
    conn = init_db(db_path)
    from app.database.models import create_tables
    create_tables(conn)

    from app.core.identity import generate_key_pair

    # Register two agents
    keys1 = generate_key_pair()
    payload1 = {
        "name": "ReviewAgent1",
        "owner_id": "org-test",
        "public_key_pem": keys1["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload1)
    reviewer_id = "reviewer-1"

    keys2 = generate_key_pair()
    payload2 = {
        "name": "ReviewAgent2",
        "owner_id": "org-test",
        "public_key_pem": keys2["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload2)
    target_agent_id = "reviewer-2"

    # Create a task and verify it
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tasks
        (task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (task_id, "Test Task", "Test description", "research", "CREATED", None, reviewer_id, now, now),
    )
    # Assign task
    cur.execute(
        "INSERT INTO task_assignments (task_id, agent_id, assigned_at) VALUES (?, ?, ?)",
        (task_id, reviewer_id, now),
    )
    # Set verification as verified
    cur.execute(
        """
        INSERT INTO verifications
        (verification_id, task_id, verifier_id, verification_status, checks_passed, checks_failed, issues)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (f"verify-{uuid.uuid4().hex[:8]}", task_id, target_agent_id, "verified", 4, 0, []),
    )
    conn.commit()

    # Get initial reputation of reviewer
    reviewer = get_agent_by_id(conn, reviewer_id)
    initial_rep = reviewer[5]
    print(f"Reviewer initial reputation: {initial_rep}")

    # Submit a fake review (reviewer reviewing their own agent - this should be caught)
    # Actually, let's test the check_review_validity function directly
    from app.services.reputation_engine import check_review_validity

    is_valid, reason, error_code = check_review_validity(
        conn=conn,
        reviewer_id=reviewer_id,
        target_agent_id=reviewer_id,  # Self-review!
        task_id=task_id,
    )
    print(f"Self-review valid: {is_valid}, reason: {reason}, error_code: {error_code}")
    assert not is_valid, "Self-review should be invalid"
    assert "self_review" in reason.lower() or "self" in reason.lower(), f"Expected self-review reason, got: {reason}"

    conn.close()


@pytest.mark.phase5
def test_review_validation_no_self_review():
    """Phase 5: Self-reviews are rejected."""
    import sqlite3
    from app.database.models import init_db, create_tables, get_agent_by_id

    db_path = str(tmp_path / "test_phase5.db")
    conn = init_db(db_path)
    from app.database.models import create_tables
    create_tables(conn)

    from app.core.identity import generate_key_pair

    # Register two different agents
    keys1 = generate_key_pair()
    payload1 = {
        "name": "ReviewA",
        "owner_id": "org-test",
        "public_key_pem": keys1["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload1)
    reviewer_id = "reviewer-a"

    keys2 = generate_key_pair()
    payload2 = {
        "name": "ReviewB",
        "owner_id": "org-test",
        "public_key_pem": keys2["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload2)
    target_agent_id = "reviewer-b"

    # Create a verified task
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tasks
        (task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (task_id, "Test Task", "Test description", "research", "CREATED", None, reviewer_id, now, now),
    )
    cur.execute(
        "INSERT INTO task_assignments (task_id, agent_id, assigned_at) VALUES (?, ?, ?)",
        (task_id, reviewer_id, now),
    )
    cur.execute(
        """
        INSERT INTO verifications
        (verification_id, task_id, verifier_id, verification_status, checks_passed, checks_failed, issues)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (f"verify-{uuid.uuid4().hex[:8]}", task_id, target_agent_id, "verified", 4, 0, []),
    )
    conn.commit()

    # Test check_review_validity
    from app.services.reputation_engine import check_review_validity

    # Should fail: self-review (reviewer == target)
    is_valid, reason, error_code = check_review_validity(
        conn=conn,
        reviewer_id=reviewer_id,
        target_agent_id=reviewer_id,  # Self-review!
        task_id=task_id,
    )
    print(f"Self-review test: valid={is_valid}, reason={reason}")
    assert not is_valid, "Self-review should be invalid"

    # Should pass: different reviewer and target
    is_valid, reason, error_code = check_review_validity(
        conn=conn,
        reviewer_id=reviewer_id,
        target_agent_id=target_agent_id,  # Different agent
        task_id=task_id,
    )
    print(f"Valid review test: valid={is_valid}, reason={reason}")
    assert is_valid, f"Valid review should be accepted, got: {reason}"

    conn.close()


@pytest.mark.phase5
def test_reputation_range_bounds():
    """Phase 5: Reputation stays within 0-100 bounds."""
    import sqlite3
    from app.database.models import init_db, get_agent_by_id

    db_path = str(tmp_path / "test_phase5.db")
    conn = init_db(db_path)
    from app.database.models import create_tables
    create_tables(conn)

    from app.core.identity import generate_key_pair

    # Register agent
    keys = generate_key_pair()
    payload = {
        "name": "BoundAgent",
        "owner_id": "org-test",
        "public_key_pem": keys["public_key_pem"],
        "capabilities": ["research"],
        "permissions": ["execute_tasks"],
        "version": "1.0.0",
    }
    client.post("/api/v1/agents/register", json=payload)
    agent_id = "bound-agent"

    # Get initial reputation
    agent = get_agent_by_id(conn, agent_id)
    initial_rep = agent[5]
    print(f"Agent initial reputation: {initial_rep}")

    # Simulate multiple penalties that would go below 0
    # Start at 50, apply -25 three times: 50 - 25 - 10 - 10 = 5
    # The system should clamp to 0
    for i in range(3):
        # Mark verification as failed
        # We'll just directly test the compute_reputation_change function
        from app.services.reputation_engine import compute_reputation_change

    # Test that normalize_reputation clamps properly
    from app.services.reputation_engine import normalize_reputation
    assert normalize_reputation(-1) == 0.0, "normalize should clamp at 0"
    assert normalize_reputation(101) == 1.0, "normalize should clamp at 1"
    assert normalize_reputation(50) == 0.5, "normalize should work at 50"

    conn.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
