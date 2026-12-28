#!/usr/bin/env python3
"""Test script for control stop/resume endpoints."""

import sys
sys.path.insert(0, r"C:\Users\kumar\OneDrive\Desktop\EDU 2.0\AgentTrust")

from fastapi.testclient import TestClient
import os

# Set admin token before importing
os.environ["AGENTTRUST_ADMIN_TOKEN"] = "dev-token-123"

# Import after setting env var
from app.main import app

def test_stop_without_token():
    """Test stop without admin token - should get 401."""
    client = TestClient(app)
    response = client.post("/api/v1/control/stop")
    print(f"Test 1 - Stop without token:")
    print(f"  Status: {response.status_code}")
    print(f"  Response: {response.json()}")
    assert response.status_code == 401
    print("  PASS")
    print()

def test_stop_wrong_token():
    """Test stop with wrong token - should get 403."""
    client = TestClient(app)
    response = client.post("/api/v1/control/stop", headers={"X-Admin-Token": "wrong-token"})
    print(f"Test 2 - Stop with wrong token:")
    print(f"  Status: {response.status_code}")
    print(f"  Response: {response.json()}")
    assert response.status_code == 403
    print("  PASS")
    print()

def test_stop_correct_token():
    """Test stop with correct token - should succeed."""
    client = TestClient(app)
    response = client.post("/api/v1/control/stop", headers={"X-Admin-Token": "dev-token-123"})
    print(f"Test 3 - Stop with correct token:")
    print(f"  Status: {response.status_code}")
    data = response.json()
    print(f"  Response: {data}")
    assert response.status_code == 200
    assert data["status"] == "stopped"
    assert "message" in data
    assert "timestamp" in data
    print("  PASS")
    print()

    # Verify system_stopped is true in DB
    from app.database.db import managed_conn
    from app.database.models import create_tables
    with managed_conn() as conn:
        create_tables(conn)
        cur = conn.cursor()
        cur.execute("SELECT key, value FROM system_config WHERE key = 'system_stopped'")
        row = cur.fetchone()
        print(f"  DB check - system_stopped: {row}")
        assert row is not None and row[1] == "true", f"Expected system_stopped=true, got {row}"
    print("  DB verified: system_stopped=true")
    print()

def test_resume_correct_token():
    """Test resume with correct token - should succeed."""
    client = TestClient(app)
    response = client.post("/api/v1/control/resume", headers={"X-Admin-Token": "dev-token-123"})
    print(f"Test 4 - Resume with correct token:")
    print(f"  Status: {response.status_code}")
    data = response.json()
    print(f"  Response: {data}")
    assert response.status_code == 200
    assert data["status"] == "resumed"
    assert "message" in data
    assert "timestamp" in data
    print("  PASS")
    print()

    # Verify system_stopped is false in DB
    from app.database.db import managed_conn
    from app.database.models import create_tables
    with managed_conn() as conn:
        create_tables(conn)
        cur = conn.cursor()
        cur.execute("SELECT key, value FROM system_config WHERE key = 'system_stopped'")
        row = cur.fetchone()
        print(f"  DB check - system_stopped: {row}")
        assert row is not None and row[1] == "false", f"Expected system_stopped=false, got {row}"
    print("  DB verified: system_stopped=false")
    print()

def test_stop_then_resume():
    """Test stop followed by resume."""
    client = TestClient(app)

    # Stop
    print("Test 5 - Stop then resume:")
    response = client.post("/api/v1/control/stop", headers={"X-Admin-Token": "dev-token-123"})
    assert response.status_code == 200
    print("  Stop: PASS")

    # Resume
    response = client.post("/api/v1/control/resume", headers={"X-Admin-Token": "dev-token-123"})
    assert response.status_code == 200
    print("  Resume: PASS")
    print()

def test_invalid_endpoint_paths():
    """Test that invalid paths return 404."""
    client = TestClient(app)
    response = client.post("/api/v1/control/invalid")
    print(f"Test 6 - Invalid endpoint:")
    print(f"  Status: {response.status_code}")
    assert response.status_code == 404
    print("  PASS")
    print()

if __name__ == "__main__":
    print("=" * 60)
    print("Control Endpoint Tests")
    print("=" * 60)
    print()

    test_stop_without_token()
    test_stop_wrong_token()
    test_stop_correct_token()
    test_resume_correct_token()
    test_stop_then_resume()
    test_invalid_endpoint_paths()

    print("=" * 60)
    print("ALL TESTS PASSED!")
    print("=" * 60)
