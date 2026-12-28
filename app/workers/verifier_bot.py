"""VerifierBot - Worker for independent task validation and verification.

VerifierBot performs independent validation and verification of task results
submitted by other workers. It uses Ed25519-based authentication
with the AgentTrust server.
"""

import time
import json
import logging
from datetime import datetime, timezone

import requests

from app.workers.base_worker import BaseWorker

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(message)s')
logger = logging.getLogger("VerifierBot")


class VerifierBot(BaseWorker):
    """VerifierBot performs independent validation and verification."""

    def __init__(self, agent_id: str = None, private_key_pem: str = None, base_url: str = "http://localhost:8000"):
        super().__init__(agent_id, private_key_pem, base_url)
        if not self.agent_id:
            # Generate key pair if not provided
            keys = generate_key_pair()
            self.agent_id = f"verifier-bot-{keys['agent_suffix']}"
            self.private_key_pem = keys["private_key_pem"]
            # Register the agent on startup
            self._register()

    def _register(self):
        """Register the VerifierBot with the central server."""
        register_url = f"{self.base_url}/api/v1/agents/register"
        payload = {
            "name": "VerifierBot",
            "owner_id": "org-verification",
            "public_key_pem": self.private_key_pem,
            "capabilities": ["verification", "analysis"],
            "permissions": ["execute_tasks"],
            "version": "1.0.0",
        }
        try:
            response = requests.post(register_url, json=payload)
            if response.status_code == 200:
                data = response.json()
                logger.info(f"VerifierBot registered as agent: {data['agent_id']}")
            else:
                logger.warning(f"Registration returned status {response.status_code}: {response.text}")
        except Exception as e:
            logger.error(f"Failed to register VerifierBot: {e}")

    def run_verification_cycle(self):
        """Run one verification cycle: fetch tasks, verify, submit verification."""
        logger.info("Starting verification cycle...")

        # Step 1: Fetch pending/assigned tasks that need verification
        tasks_response = self.request("GET", "/api/v1/tasks")
        if tasks_response.status_code != 200:
            logger.error(f"Failed to fetch tasks: {tasks_response.text}")
            return

        tasks = tasks_response.json().get("tasks", [])
        if not tasks:
            logger.info("No tasks available for verification")
            return

        # Step 2: Try to find tasks with submitted results needing verification
        for task in tasks:
            task_id = task["task_id"]
            task_status = task.get("status", "")

            # VerifierBot verifies tasks that are in RUNNING or have results submitted
            if task_status in ["running", "submitted"]:
                # Attempt verification
                verify_response = self.request("POST", f"/api/v1/tasks/{task_id}/verify")
                if verify_response.status_code == 200:
                    logger.info(f"VerifierBot verified task {task_id}")

                    # After verification, submit final result
                    # Get the verification result
                    result_response = self.request("GET", f"/api/v1/tasks/{task_id}/result")
                    if result_response.status_code == 200:
                        logger.info(f"VerifierBot retrieved result for verified task {task_id}")

                break  # Verify one task per cycle

        # Send heartbeat
        self.send_heartbeat()

    def run(self):
        """Main run loop for VerifierBot."""
        logger.info(f"VerifierBot starting with agent_id: {self.agent_id}")
        cycle_count = 0

        while True:
            try:
                cycle_count += 1
                logger.info(f"VerifierBot cycle #{cycle_count}")
                self.run_verification_cycle()
                # Wait before next cycle
                time.sleep(5)
            except KeyboardInterrupt:
                logger.info("VerifierBot shutting down")
                break
            except Exception as e:
                logger.error(f"Error in verification cycle: {e}")
                time.sleep(2)


if __name__ == "__main__":
    import sys
    agent_id = sys.argv[1] if len(sys.argv) > 1 else None
    bot = VerifierBot(agent_id=agent_id)
    bot.run()
