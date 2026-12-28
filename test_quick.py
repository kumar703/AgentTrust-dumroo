import sys
sys.path.insert(0, r"C:\Users\kumar\OneDrive\Desktop\EDU 2.0\AgentTrust")

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

# Quick test: valid signed request
from app.core.identity import generate_key_pair, sign_message
from app.core.authentication import compute_body_hash, build_canonical_message
import base64
import time
from datetime import datetime, timezone

keys = generate_key_pair()
agent_id = "test-agent-001"

timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
nonce = f"{int(time.time() * 1000000)}-abc123"

body = b'{"action": "search"}'
body_hash = compute_body_hash(body)
canonical = build_canonical_message(agent_id, timestamp, nonce, "POST", "/api/v1/agents/search", body_hash)

signature = sign_message(keys["private_key_pem"], canonical.encode("utf-8"))

headers = {
    "X-Agent-ID": agent_id,
    "X-Agent-Timestamp": timestamp,
    "X-Agent-Nonce": nonce,
    "X-Agent-Signature": signature,
}

print("Headers:", headers)
print("Signature type:", type(signature))
print("Signature:", signature[:50] if isinstance(signature, str) else signature[:50])

response = client.post("/api/v1/agents/search", json=body, headers=headers)
print("Status:", response.status_code)
print("Response:", response.json())
