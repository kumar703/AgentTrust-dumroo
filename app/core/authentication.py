"""Request signing and verification for Ed25519-based agent authentication.

Canonical Signing Format:
=========================
The message to sign is constructed as newline-separated fields:

1. Protocol version: "AgentTrust/1.0"
2. Agent ID: The agent's unique identifier (e.g., "agent-abc12345")
3. Timestamp: ISO 8601 UTC timestamp (e.g., "2024-01-15T10:30:00Z")
4. Nonce: A unique random string per request
5. HTTP method: Uppercase (GET, POST, PUT, DELETE, etc.)
6. Request path: Exact path including query string if present
7. Request body hash: SHA-256 hex digest of the raw request body bytes

Encoding:
- String fields are UTF-8 encoded
- Body hash is computed on raw bytes (not reparsed/serialized JSON)
- Signature is Base64-encoded

Example signed message:
AgentTrust/1.0
agent-abc12345
2024-01-15T10:30:00Z
xyz789 nonce
POST
/api/v1/agents/search
a1b2c3d4e5f6... (64-char hex SHA-256 hash)
"""

import hashlib
import base64
import time
from datetime import datetime, timezone
from typing import Optional, Tuple

from app.core.identity import sign_message, verify_signature


# Protocol version for signing
PROTOCOL_VERSION = "AgentTrust/1.0"

# Timestamp validity window in seconds (5 minutes)
TIMESTAMP_WINDOW_SECONDS = 300

# HTTP headers expected for authentication
HEADER_AGENT_ID = "X-Agent-ID"
HEADER_TIMESTAMP = "X-Agent-Timestamp"
HEADER_NONCE = "X-Agent-Nonce"
HEADER_SIGNATURE = "X-Agent-Signature"


def compute_body_hash(body: bytes) -> str:
    """Compute SHA-256 hex digest of raw request body bytes.

    This must be computed on the raw bytes exactly as received,
    not on a parsed/reserialized JSON representation.
    """
    return hashlib.sha256(body).hexdigest()


def build_canonical_message(
    agent_id: str,
    timestamp: str,
    nonce: str,
    method: str,
    path: str,
    body_hash: str,
) -> str:
    """Build the canonical message string for signing.

    Fields are newline-separated in the prescribed order.
    """
    return "\n".join([
        PROTOCOL_VERSION,
        agent_id,
        timestamp,
        nonce,
        method.upper(),
        path,
        body_hash,
    ])


def sign_request(
    private_key_pem: str,
    agent_id: str,
    method: str,
    path: str,
    body: bytes,
    nonce: Optional[str] = None,
    timestamp: Optional[str] = None,
) -> Tuple[dict, str]:
    """Sign an HTTP request for agent authentication.

    Returns a tuple of (headers dict, canonical message string).
    The caller should include X-Agent-ID, X-Agent-Timestamp,
    X-Agent-Nonce, and X-Agent-Signature in the request headers.

    Args:
        private_key_pem: The agent's Ed25519 private key in PEM format
        agent_id: The agent's unique identifier
        method: HTTP method (GET, POST, etc.)
        path: Request path, optionally including query string
        body: Raw request body bytes (empty bytes for no body)
        nonce: Optional nonce (generated if not provided)
        timestamp: Optional ISO 8601 timestamp (generated if not provided)

    Returns:
        Tuple of (headers dict, canonical message string for debugging)
    """
    # Generate timestamp if not provided
    if timestamp is None:
        timestamp = datetime.now(timezone.utc).isoformat()

    # Generate nonce if not provided
    if nonce is None:
        nonce = f"{int(time.time() * 1000000)}-{base64.b64encode(__import__('os').urandom(8)).decode('utf-8').rstrip('=')}"

    # Compute body hash
    body_hash = compute_body_hash(body)

    # Build canonical message
    canonical_message = build_canonical_message(
        agent_id, timestamp, nonce, method, path, body_hash
    )

    # Sign the canonical message
    signature = sign_message(private_key_pem, canonical_message.encode("utf-8"))

    # Build headers
    headers = {
        HEADER_AGENT_ID: agent_id,
        HEADER_TIMESTAMP: timestamp,
        HEADER_NONCE: nonce,
        HEADER_SIGNATURE: signature,
    }

    return headers, canonical_message


def verify_request_authenticity(
    public_key_pem: str,
    agent_id: str,
    timestamp: str,
    nonce: str,
    signature_b64: str,
    method: str,
    path: str,
    body: bytes,
    max_timestamp_age_seconds: int = TIMESTAMP_WINDOW_SECONDS,
) -> bool:
    """Verify the authenticity of a signed request.

    Returns True if the signature is valid AND the timestamp is within
    the allowed window. Returns False otherwise.

    Args:
        public_key_pem: The agent's registered Ed25519 public key in PEM format
        agent_id: The agent ID from the request headers
        timestamp: ISO 8601 timestamp from the request headers
        nonce: Nonce from the request headers
        signature_b64: Base64-encoded signature from the request headers
        method: HTTP method (GET, POST, etc.)
        path: Request path with optional query string
        body: Raw request body bytes
        max_timestamp_age_seconds: Maximum allowed age for timestamp

    Returns:
        True if authentication is valid, False otherwise
    """
    # Compute body hash
    body_hash = compute_body_hash(body)

    # Build expected canonical message
    expected_message = build_canonical_message(
        agent_id, timestamp, nonce, method, path, body_hash
    )

    # Verify timestamp is within allowed window
    try:
        # Parse ISO 8601 timestamp
        ts = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        age_seconds = abs((now - ts).total_seconds())

        if age_seconds > max_timestamp_age_seconds:
            return False
    except (ValueError, TypeError):
        return False

    # Verify signature
    is_valid = verify_signature(
        public_key_pem,
        expected_message.encode("utf-8"),
        signature_b64,
    )

    return is_valid