"""Integration tests for agent registration and profile endpoints."""

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core.identity import generate_key_pair
from app.database.db import init_db
from app.database.models import create_tables
import app.database.db as db_mod


@pytest.fixture(autouse=True)
def override_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_api.db"
    monkeypatch.setattr(db_mod, "DATABASE_PATH", str(test_db))
    conn = init_db(str(test_db))
    create_tables(conn)
    conn.close()
    yield


client = TestClient(app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_agent_registration_and_retrieval():
    keys = generate_key_pair()
    payload = {
        "name": "ResearchBot",
        "owner_id": "org-dumroo",
        "public_key_pem": keys["public_key_pem"],
        "capabilities": ["search", "collect_evidence"],
        "permissions": ["read_sources", "submit_evidence"],
        "version": "1.0.0",
    }

    response = client.post("/api/v1/agents/register", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "agent_id" in data
    assert data["name"] == "ResearchBot"
    assert data["reputation"] == 50
    assert data["identity_status"] == "pending"
    assert data["status"] == "active"

    agent_id = data["agent_id"]

    # Test GET /api/v1/agents/{agent_id}
    res_get = client.get(f"/api/v1/agents/{agent_id}")
    assert res_get.status_code == 200
    agent_data = res_get.json()
    assert agent_data["agent_id"] == agent_id
    assert agent_data["public_key_pem"] == keys["public_key_pem"]

    # Test GET /api/v1/agents/{agent_id}/reputation
    res_rep = client.get(f"/api/v1/agents/{agent_id}/reputation")
    assert res_rep.status_code == 200
    assert res_rep.json()["reputation"] == 50

    # Test GET /api/v1/agents (listing)
    res_list = client.get("/api/v1/agents")
    assert res_list.status_code == 200
    agents_list = res_list.json()
    assert len(agents_list) >= 1
    assert any(a["agent_id"] == agent_id for a in agents_list)


def test_duplicate_public_key_rejection():
    keys = generate_key_pair()
    payload = {
        "name": "Bot1",
        "owner_id": "org-dumroo",
        "public_key_pem": keys["public_key_pem"],
        "capabilities": ["search"],
        "permissions": ["read"],
    }

    # First registration
    res1 = client.post("/api/v1/agents/register", json=payload)
    assert res1.status_code == 200

    # Second registration with same public key
    payload2 = {
        "name": "Bot2",
        "owner_id": "org-dumroo",
        "public_key_pem": keys["public_key_pem"],
        "capabilities": ["search"],
        "permissions": ["read"],
    }
    res2 = client.post("/api/v1/agents/register", json=payload2)
    assert res2.status_code == 409
    assert "already registered" in res2.json()["detail"]