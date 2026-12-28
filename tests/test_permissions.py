"""Permission enforcement tests for AgentTrust.

Tests cover permission checking, enforcement, and the requirement that
authenticated agents must have registered permissions to access endpoints."""
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core.identity import generate_key_pair
from app.database.db import init_db, managed_conn
from app.database.models import create_tables
import app.database.db as db_mod


@pytest.fixture(autouse=True)
def override_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_perm.db"
    monkeypatch.setattr(db_mod, "DATABASE_PATH", str(test_db))
    conn = init_db(str(test_db))
    create_tables(conn)
    conn.close()
    yield


client = TestClient(app)


def _register_agent(client, name, permissions, public_key_pem=None):
    """Helper to register an agent."""
    if public_key_pem is None:
        keys = generate_key_pair()
        public_key_pem = keys["public_key_pem"]
    payload = {
        "name": name,
        "owner_id": "org-test",
        "public_key_pem": public_key_pem,
        "capabilities": ["search"],
        "permissions": permissions,
        "version": "1.0.0",
    }
    response = client.post("/api/v1/agents/register", json=payload)
    assert response.status_code == 200
    return response.json()["agent_id"], keys


@pytest.mark.perm
def test_agent_without_execute_tasks_permission_rejected():
    """Test: Agent without execute_tasks permission gets 403 on perform-task."""
    agent_id, keys = _register_agent(client, "NoPermAgent", permissions=["read_sources"])

    timestamp = "2024-01-15T10:30:00Z"
    nonce = "nonce-123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "execute_task"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/perform-task", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))
    b64_sig = base64.b64encode(signature).decode("utf-8")

    response = client.post("/api/v1/agents/perform-task", json=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": b64_sig,
    })
    assert response.status_code == 403, f"Expected 403, got {response.status_code}: {response.json()}"


@pytest.mark.perm
def test_agent_with_execute_tasks_permission_accepted():
    """Test: Agent with execute_tasks permission can access perform-task."""
    agent_id, keys = _register_agent(client, "WithPermAgent", permissions=["execute_tasks"])

    timestamp = "2024-01-15T10:30:00Z"
    nonce = "nonce-123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "execute_task"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/perform-task", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))
    b64_sig = base64.b64encode(signature).decode("utf-8")

    response = client.post("/api/v1/agents/perform-task", json=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": b64_sig,
    })
    assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.json()}"


@pytest.mark.perm
def test_agent_with_read_only_cannot_execute_tasks():
    """Test: Agent with only read_sources permission cannot execute tasks."""
    agent_id, keys = _register_agent(client, "ReadOnlyAgent", permissions=["read_sources"])

    timestamp = "2024-01-15T10:30:00Z"
    nonce = "nonce-123"

    from app.core.authentication import compute_body_hash, build_canonical_message
    from app.core.identity import sign_message

    body = b'{"action": "execute_task"}'
    body_hash = compute_body_hash(body)
    canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/perform-task", body_hash)
    signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))
    b64_sig = base64.b64encode(signature).decode("utf-8")

    response = client.post("/api/v1/agents/perform-task", json=body, headers={
        "X-Agent-ID": agent_id,
        "X-Agent-Timestamp": timestamp,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": b64_sig,
    })
    assert response.status_code == 403, f"Expected 403, got {response.status_code}: {response.json()}"
