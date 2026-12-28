"""Test script for control endpoints."""

import sys
sys.path.insert(0, r"C:\Users\kumar\OneDrive\Desktop\EDU 2.0\AgentTrust")

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

# Test 1: Stop without admin token (should fail)
print("=" * 60)
print("Test 1: Stop without admin token")
print("=" * 60)
response = client.post("/api/v1/control/stop")
print(f"Status: {response.status_code}")
print(f"Response: {response.json()}")
assert response.status_code in (401, 403), f"Expected 401/403, got {response.status_code}"
print("PASS: Stop without token rejected\n")

# Test 2: Stop with wrong token
print("=" * 60)
print("Test 2: Stop with wrong admin token")
print("=" * 60)
response = client.post("/api/v1/control/stop", headers={"X-Admin-Token": "wrong-token"})
print(f"Status: {response.status_code}")
print(f"Response: {response.json()}")
assert response.status_code == 403, f"Expected 403, got {response.status_code}"
print("PASS: Wrong token rejected\n")

# Test 3: Stop with correct token
print("=" * 60)
print("Test 3: Stop with correct admin token")
print("=" * 60)
# We need to set the admin token in the app
import os
os.environ["AGENTTRUST_ADMIN_TOKEN"] = "dev-token-123"

# Re-import to get the new env var
from app.main import app as app2
client2 = TestClient(app2)

response = client2.post("/api/v1/control/stop", headers={"X-Admin-Token": "dev-token-123"})
print(f"Status: {response.status_code}")
print(f"Response: {response.json()}")
assert response.status_code == 200, f"Expected 200, got {response.status_code}"
data = response.json()
assert data["status"] == "stopped", f"Expected 'stopped', got {data['status']}"
print("PASS: System stopped successfully\n")

# Test 4: Check system stopped state
print("=" * 60)
print("Test 4: Check system_stopped state after stop")
print("=" * 60)
# The system_config table should have system_stopped = true
from app.database.db import managed_conn
from app.database.models import create_tables

with managed_conn() as conn:
    create_tables(conn)
    cur = conn.cursor()
    cur.execute("SELECT key, value FROM system_config WHERE key = 'system_stopped'")
    row = cur.fetchone()
    print(f"system_config: {row}")
    assert row is not None and row[1] == "true", f"Expected system_stopped=true, got {row}"
print("PASS: system_stopped=true in DB\n")

# Test 5: Resume with correct token
print("=" * 60)
print("Test 5: Resume with correct admin token")
print("=" * 60)
response = client2.post("/api/v1/control/resume", headers={"X-Admin-Token": "dev-token-123"})
print(f"Status: {response.status_code}")
print(f"Response: {response.json()}")
assert response.status_code == 200, f"Expected 200, got {response.status_code}"
data = response.json()
assert data["status"] == "resumed", f"Expected 'resumed', got {data['status']}"
print("PASS: System resumed successfully\n")

# Test 6: Check system stopped cleared after resume
print("=" * 60)
print("Test 6: Check system_stopped cleared after resume")
print("=" * 60)
with managed_conn() as conn:
    create_tables(conn)
    cur = conn.cursor()
    cur.execute("SELECT key, value FROM system_config WHERE key = 'system_stopped'")
    row = cur.fetchone()
    print(f"system_config: {row}")
    assert row is not None and row[1] == "false", f"Expected system_stopped=false, got {row}"
print("PASS: system_stopped=false in DB\n")

# Test 7: Stop again after resume
print("=" * 60)
print("Test 7: Stop again after resume")
print("=" * 60)
response = client2.post("/api/v1/control/stop", headers={"X-Admin-Token": "dev-token-123"})
print(f"Status: {response.status_code}")
print(f"Response: {response.json()}")
assert response.status_code == 200, f"Expected 200, got {response.status_code}"
data = response.json()
assert data["status"] == "stopped", f"Expected 'stopped', got {data['status']}"
print("PASS: System stopped again successfully\n")

# Test 8: Resume again
print("=" * 60)
print("Test 8: Resume again")
print("=" * 60)
response = client2.post("/api/v1/control/resume", headers={"X-Admin-Token": "dev-token-123"})
print(f"Status: {response.status_code}")
print(f"Response: {response.json()}")
assert response.status_code == 200, f"Expected 200, got {response.status_code}"
print("PASS: System resumed again successfully\n")

print("=" * 60)
print("ALL TESTS PASSED!")
print("=" * 60)
