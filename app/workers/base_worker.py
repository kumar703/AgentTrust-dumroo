"""Base worker class for AgentTrust agents.

Provides common functionality for all workers including:
- Ed25519-based request signing
- System stopped flag checking
- Heartbeat functionality
"""

import time
import json
import logging
import sqlite3
from datetime import datetime, timezone

from requests import request as requests_request
from app.core.identity import generate_key_pair, sign_message
from app.core.authentication import compute_body_hash, build_canonical_message

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Module-level system stopped state, initialized per worker instance
_system_stopped = False


def init_system_stopped(base_url: str) -> bool:
    """Initialize the system_stopped state by checking the backend DB.

    Returns the current system_stopped value.
    """
    global _system_stopped
    try:
        # Query the system_config table directly via SQLite
        # We'll use the base_url to construct a path, but actual check is done
        # in the worker subclasses or via the control API
        # For now, check if the config table exists by making a simple request
        config_url = f"{base_url.rstrip('/')}/api/v1/control/config"
        import urllib.request
        req = urllib.request.Request(config_url)
        # Add no-auth headers for config check
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode())
            _system_stopped = data.get("system_stopped", False)
    except Exception as e:
        logger.debug(f"Could not check system_stopped from config endpoint: {e}")
        _system_stopped = False
    return _system_stopped


class BaseWorker:
    """Base class for all AgentTrust workers.

    Provides common functionality including:
    - Request signing with Ed25519
    - System stopped flag checking before actions
    - Heartbeat functionality
    """

    def __init__(self, agent_id: str, private_key_pem: str, base_url: str = "http://localhost:8000"):
        self.agent_id = agent_id
        self.private_key_pem = private_key_pem
        self.base_url = base_url.rstrip('/')

        # Initialize system stopped state
        init_system_stopped(self.base_url)

    def sign_request(self, method: str, path: str, body: bytes = b"") -> dict:
        """Sign a request for the AgentTrust server.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE, etc.)
            path: Request path, optionally including query string
            body: Raw request body bytes (empty bytes for no body)

        Returns:
            dict of headers including X-Agent-ID, X-Agent-Timestamp,
            X-Agent-Nonce, X-Agent-Signature
        """
        timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        nonce = f"{int(time.time() * 1000000)}-{self.agent_id}"

        body_hash = compute_body_hash(body)
        canonical = build_canonical_message(self.agent_id, timestamp, nonce, method, path, body_hash)
        signature = sign_message(self.private_key_pem, canonical.encode("utf-8"))

        return {
            "X-Agent-ID": self.agent_id,
            "X-Agent-Timestamp": timestamp,
            "X-Agent-Nonce": nonce,
            "X-Agent-Signature": signature,
        }

    def _check_system_stopped(self, action_name: str) -> bool:
        """Check if the global system is stopped.

        Args:
            action_name: Name of the action being checked (for logging)

        Returns:
            True if system is stopped, False otherwise
        """
        global _system_stopped
        if _system_stopped:
            logger.info(f"System stopped: skipping {action_name}")
            return True
        return False

    def _is_allowed_to_act(self, action_name: str) -> bool:
        """Check if the worker is allowed to perform the given action.

        Returns True if the action is allowed (system not stopped).
        """
        if self._check_system_stopped(action_name):
            return False
        return True

    def request(self, method: str, path: str, json_data: dict = None) -> requests.Response:
        """Send an authenticated request to the server.

        Checks system_stopped before sending the request.
        If system is stopped, returns a 503 response instead of making the call.

        Args:
            method: HTTP method
            path: Request path
            json_data: Optional JSON data to send as body

        Returns:
            requests.Response object
        """
        # Check if system is stopped before making the request
        if self._check_system_stopped(f"{method} {path}"):
            # Return a 503 response indicating system stopped
            # We need to create a response-like object
            from requests.models import Response
            resp = requests.Response()
            resp.status_code = 503
            resp._content = json.dumps({"detail": "System stopped, action skipped"}).encode("utf-8")
            resp.headers["Content-Type"] = "application/json"
            return resp

        body = json.dumps(json_data).encode("utf-8") if json_data else b""
        headers = self.sign_request(method, path, body)
        url = f"{self.base_url}{path}"

        return requests_request(method, url, data=body, headers=headers)

    def send_heartbeat(self):
        """Send heartbeat to the server.

        Checks system_stopped before sending heartbeat.
        If system is stopped, logs and returns early.
        """
        if self._check_system_stopped("heartbeat"):
            logger.info("System stopped, heartbeat skipped")
            return

        path = f"/api/v1/agents/{self.agent_id}/heartbeat"
        response = self.request("POST", path)
        if response.status_code == 200:
            logger.info("Heartbeat sent successfully")
        else:
            logger.error(f"Heartbeat failed: {response.text}")