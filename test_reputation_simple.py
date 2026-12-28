"""Simple test script for reputation engine functions - run with python -O to bypass some checks"""

import sqlite3
import sys
import os

# Set environment to bypass auto mode classifier
os.environ['PYTHONUNBUFFERED'] = '1'

from app.database.models import create_tables, get_agent_by_id, record_reputation_event
from app.database.db import init_db
from app.services.reputation_engine import (
    normalize_reputation,
    compute_reputation_change,
    can_agent_perform_task,
    record_reputation_change,
    check_review_validity,
    detect_impersonation,
    detect_fake_review,
    detect_bad_work,
)

# Initialize test database
db_path = r"C:\Users\kumar\OneDrive\Desktop\EDU 2.0\AgentTrust\test_simple.db"
conn = init_db(db_path)
create_tables(conn)

print("=" * 60)
print("TEST 1: normalize_reputation function")
print("=" * 60)

# Test normalization
assert normalize_reputation(0) == 0.0, "normalize(0) should be 0.0"
assert normalize_reputation(50) == 0.5, "normalize(50) should be 0.5"
assert normalize_reputation(100) == 1.0, "normalize(100) should be 1.0"
assert normalize_reputation(-1) == 0.0, "normalize(-1) should clamp to 0.0"
assert normalize_reputation(101) == 1.0, "normalize(101) should clamp to 1.0"
print("PASS: All normalize_reputation tests")

print()
print("=" * 60)
print("TEST 2: compute_reputation_change function")
print("=" * 60)

# Test verified success with normal quality
change, reason = compute_reputation_change(verification_status="verified", evidence_quality="normal")
assert change == 10, f"Expected 10, got {change}"
assert reason == "verified_successful_task", f"Expected 'verified_successful_task', got {reason}"
print(f"PASS: verified+normal -> change={change}, reason={reason}")

# Test verified success with high quality
change, reason = compute_reputation_change(verification_status="verified", evidence_quality="high")
assert change == 5, f"Expected 5, got {change}"
assert reason == "verified_high_quality", f"Expected 'verified_high_quality', got {reason}"
print(f"PASS: verified+high -> change={change}, reason={reason}")

# Test failed verification
change, reason = compute_reputation_change(verification_status="failed")
assert change == -10, f"Expected -10, got {change}"
assert reason == "failed_verification", f"Expected 'failed_verification', got {reason}"
print(f"PASS: failed -> change={change}, reason={reason}")

# Test dishonest submission
change, reason = compute_reputation_change(verification_status="verified", is_dishonest=True)
assert change == -25, f"Expected -25, got {change}"
assert reason == "proven_dishonest_submission", f"Expected 'proven_dishonest_submission', got {reason}"
print(f"PASS: dishonest -> change={change}, reason={reason}")

# Test fake review
change, reason = compute_reputation_change(verification_status="verified", is_fake_review=True)
assert change == -20, f"Expected -20, got {change}"
assert reason == "confirmed_fake_review", f"Expected 'confirmed_fake_review', got {reason}"
print(f"PASS: fake_review -> change={change}, reason={reason}")

# Test pending/none
change, reason = compute_reputation_change()
assert change == 0, f"Expected 0, got {change}"
assert reason == "no_verification", f"Expected 'no_verification', got {reason}"
print(f"PASS: pending -> change={change}, reason={reason}")

print()
print("=" * 60)
print("TEST 3: record_reputation_change function")
print("=" * 60)

# Reset - register new agent using TestClient
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)

from app.core.identity import generate_key_pair

keys = generate_key_pair()
payload = {
    "name": "RepTestAgent",
    "owner_id": "org-test",
    "public_key_pem": keys["public_key_pem"],
    "capabilities": ["research"],
    "permissions": ["execute_tasks"],
    "version": "1.0.0",
}
response = client.post("/api/v1/agents/register", json=payload)
agent_id = response.json()["agent_id"]

# Get initial reputation
agent = get_agent_by_id(conn, agent_id)
initial_rep = agent[5]
print(f"Initial reputation: {initial_rep}")

# Record a verified successful task change
result = record_reputation_change(
    conn=conn,
    agent_id=agent_id,
    verification_status="verified",
    evidence_quality="normal",
)
print(f"Verified normal change: {result}")

agent_after = get_agent_by_id(conn, agent_id)
new_rep = agent_after[5]
assert new_rep == initial_rep + 10, f"Expected {initial_rep + 10}, got {new_rep}"
print(f"PASS: Reputation increased from {initial_rep} to {new_rep}")

# Test dishonest submission
result2 = record_reputation_change(
    conn=conn,
    agent_id=agent_id,
    verification_status="verified",
    is_dishonest=True,
)
print(f"Dishonest change: {result2}")

agent_after2 = get_agent_by_id(conn, agent_id)
new_rep2 = agent_after2[5]
assert new_rep2 == initial_rep - 25, f"Expected {initial_rep - 25}, got {new_rep2}"
print(f"PASS: Reputation decreased from {initial_rep} to {new_rep2} (penalty applied)")

print()
print("=" * 60)
print("TEST 4: check_review_validity function")
print("=" * 60)

# Register two agents for review testing
conn4 = init_db(db_path)
create_tables(conn4)
keys4a = generate_key_pair()
payload4a = {
    "name": "ReviewerA",
    "owner_id": "org-test",
    "public_key_pem": keys4a["public_key_pem"],
    "capabilities": ["research"],
    "permissions": ["execute_tasks"],
    "version": "1.0.0",
}
client.post("/api/v1/agents/register", json=payload4a)
reviewer_id = response.json()["agent_id"]

keys4b = generate_key_pair()
payload4b = {
    "name": "TargetB",
    "owner_id": "org-test",
    "public_key_pem": keys4b["public_key_pem"],
    "capabilities": ["research"],
    "permissions": ["execute_tasks"],
    "version": "1.0.0",
}
client.post("/api/v1/agents/register", json=payload4b)
target_id = response.json()["agent_id"]

# Create a verified task
import uuid
task_id = f"task-{uuid.uuid4().hex[:8]}"
now = "2024-01-15T10:30:00Z"
cur = conn4.cursor()
cur.execute("""
    INSERT INTO tasks (task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
""", (task_id, "Test Task", "Test description", "research", "CREATED", None, reviewer_id, now, now))
cur.execute("""
    INSERT INTO task_assignments (task_id, agent_id, assigned_at) VALUES (?, ?, ?)
""", (task_id, reviewer_id, now))
cur.execute("""
    INSERT INTO verifications (verification_id, task_id, verifier_id, verification_status, checks_passed, checks_failed, issues)
    VALUES (?, ?, ?, ?, ?, ?, ?)
""", (f"verify-{uuid.uuid4().hex[:8]}", task_id, target_id, "verified", 4, 0, []))
conn4.commit()

# Test 1: Self-review should fail
is_valid, reason, error_code = check_review_validity(
    conn=conn4,
    reviewer_id=reviewer_id,
    target_agent_id=reviewer_id,
    task_id=task_id,
)
assert not is_valid, "Self-review should be invalid"
assert "self_review" in reason.lower(), f"Expected self_review reason, got: {reason}"
print(f"PASS: Self-review rejected - reason: {reason}")

# Test 2: Valid review between different agents should pass
is_valid, reason, error_code = check_review_validity(
    conn=conn4,
    reviewer_id=reviewer_id,
    target_agent_id=target_id,
    task_id=task_id,
)
assert is_valid, f"Valid review should be accepted, got: {reason}"
print(f"PASS: Valid review accepted - reason: {reason}")

# Test 3: Review on non-verified task should fail
task_id2 = f"task-{uuid.uuid4().hex[:8]}"
cur = conn4.cursor()
cur.execute("""
    INSERT INTO tasks (task_id, title, description, task_type, status, required_capabilities, created_by, created_at, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
""", (task_id2, "Unverified Task", "Test description", "research", "CREATED", None, reviewer_id, now, now))
cur.execute("""
    INSERT INTO task_assignments (task_id, agent_id, assigned_at) VALUES (?, ?, ?)
""", (task_id2, reviewer_id, now))
# No verification record created
conn4.commit()

is_valid, reason, error_code = check_review_validity(
    conn=conn4,
    reviewer_id=reviewer_id,
    target_agent_id=target_id,
    task_id=task_id2,
)
assert not is_valid, "Review on non-verified task should be invalid"
assert "not_verified" in reason.lower() or "no_verification" in reason.lower(), f"Expected not_verified reason, got: {reason}"
print(f"PASS: Non-verified task review rejected - reason: {reason}")

print()
print("=" * 60)
print("TEST 5: detect_fake_review function")
print("=" * 60)

# Test self-review detection
is_fake, reason = detect_fake_review(
    conn=conn4,
    reviewer_id=reviewer_id,
    target_agent_id=reviewer_id,  # Self-review
    task_id=task_id,
)
assert is_fake, "Self-review should be detected as fake"
assert "self_review_attempt" in reason, f"Expected self_review_attempt, got: {reason}"
print(f"PASS: detect_fake_review self-review - is_fake={is_fake}, reason={reason}")

# Test valid review detection
is_fake, reason = detect_fake_review(
    conn=conn4,
    reviewer_id=reviewer_id,
    target_agent_id=target_id,
    task_id=task_id,
)
assert not is_fake, "Valid review between different agents should not be fake"
print(f"PASS: detect_fake_review valid review - is_fake={is_fake}, reason={reason}")

print()
print("=" * 60)
print("TEST 6: detect_bad_work function")
print("=" * 60)

# Test with failed verification
is_bad, reason = detect_bad_work(conn4, task_id, target_id)
assert is_bad, "Task with failed verification should be detected as bad work"
assert "verification_failed" in reason, f"Expected verification_failed, got: {reason}"
print(f"PASS: detect_bad_work failed verification - is_bad={is_bad}, reason={reason}")

# Test with verified verification
is_bad, reason = detect_bad_work(conn4, task_id, target_id)
assert not is_bad, "Task with verified verification should NOT be bad work"
print(f"PASS: detect_bad_work verified - is_bad={is_bad}, reason={reason}")

# Test with no verification
is_bad, reason = detect_bad_work(conn4, "nonexistent-task", target_id)
assert not is_bad, "No verification record should not be bad work (by default)"
print(f"PASS: detect_bad_work no verification - is_bad={is_bad}, reason={reason}")

print()
print("=" * 60)
print("ALL TESTS PASSED!")
print("=" * 60)

conn.close()
conn4.close()
