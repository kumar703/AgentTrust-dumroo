"""ResearchBot - Worker for renewable energy research tasks.

ResearchBot performs research on renewable energy topics and submits
structured results for verification. It uses Ed25519-based authentication
with the AgentTrust server.
"""

import time
import json
import logging
from datetime import datetime, timezone

import requests

from app.workers.base_worker import BaseWorker

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("ResearchBot")


class ResearchBot(BaseWorker):
    """ResearchBot performs renewable energy research tasks."""

    def __init__(self, agent_id: str = None, private_key_pem: str = None, base_url: str = "http://localhost:8000"):
        super().__init__(agent_id, private_key_pem, base_url)
        if not self.agent_id:
            # Generate key pair if not provided
            keys = generate_key_pair()
            self.agent_id = f"research-bot-{keys['agent_suffix']}"
            self.private_key_pem = keys["private_key_pem"]
            # Register the agent on startup
            self._register()

    def _register(self):
        """Register the ResearchBot with the central server."""
        register_url = f"{self.base_url}/api/v1/agents/register"
        payload = {
            "name": "ResearchBot",
            "owner_id": "org-research",
            "public_key_pem": self.private_key_pem,
            "capabilities": ["research", "analysis"],
            "permissions": ["execute_tasks"],
            "version": "1.0.0",
        }
        try:
            response = requests.post(register_url, json=payload)
            if response.status_code == 200:
                data = response.json()
                logger.info(f"ResearchBot registered as agent: {data['agent_id']}")
            else:
                logger.warning(f"Registration returned status {response.status_code}: {response.text}")
        except Exception as e:
            logger.error(f"Failed to register ResearchBot: {e}")

    def run_research_cycle(self):
        """Run one research cycle: fetch task, execute, submit result."""
        logger.info("Starting research cycle...")

        # Step 1: Fetch available tasks
        tasks_response = self.request("GET", "/api/v1/tasks")
        if tasks_response.status_code != 200:
            logger.error(f"Failed to fetch tasks: {tasks_response.text}")
            return

        tasks = tasks_response.json().get("tasks", [])
        if not tasks:
            logger.info("No tasks available")
            return

        # Step 2: Try to claim a CREATED task
        for task in tasks:
            task_id = task["task_id"]
            # Claim the task
            claim_response = self.request("POST", f"/api/v1/tasks/{task_id}/claim")
            if claim_response.status_code == 200:
                logger.info(f"ResearchBot claimed task {task_id}")

                # Step 3: Mark task as running
                running_response = self.request("POST", f"/api/v1/tasks/{task_id}/running")
                if running_response.status_code == 200:
                    logger.info(f"ResearchBot marked task {task_id} as running")

                    # Step 4: Execute research (deterministic based on task description)
                    research_result = self._perform_research(task)

                    # Step 5: Submit result
                    submit_response = self.request("POST", f"/api/v1/tasks/{task_id}/submit", json_data=research_result)
                    if submit_response.status_code == 200:
                        logger.info(f"ResearchBot submitted result for task {task_id}")
                    else:
                        logger.error(f"Failed to submit result: {submit_response.text}")

                # Step 6: Try verification
                self._attempt_verification(task_id)

                break  # Claim only one task per cycle

        # Send heartbeat
        self.send_heartbeat()

    def _perform_research(self, task: dict) -> dict:
        """Perform research based on task description."""
        description = task.get("description", "").lower()
        title = task.get("title", "research task")

        # Simulate research based on topic
        if "solar" in description:
            result = {
                "energy_source": "solar",
                "efficiency": "22.5%",
                "cost_per_kwh": "$0.08",
                "findings": "Solar photovoltaic efficiency has improved significantly with perovskite cells.",
                "data_points": [
                    {"year": 2020, "efficiency": "20.1%"},
                    {"year": 2023, "efficiency": "22.5%"},
                    {"year": 2025, "efficiency": "24.1%"}
                ]
            }
        elif "wind" in description:
            result = {
                "energy_source": "wind",
                "capacity_factor": "38%",
                "cost_per_kwh": "$0.06",
                "findings": "Offshore wind capacity factors have improved with larger turbine designs.",
                "data_points": [
                    {"year": 2020, "capacity_factor": "35%"},
                    {"year": 2023, "capacity_factor": "38%"},
                    {"year": 2025, "capacity_factor": "41%"}
                ]
            }
        elif "battery" in description or "storage" in description:
            result = {
                "energy_storage": "lithium-ion",
                "energy_density": "250 Wh/kg",
                "cycle_life": "2000 cycles",
                "findings": "Lithium-ion battery technology continues to improve energy density.",
                "data_points": [
                    {"year": 2020, "energy_density": "200 Wh/kg"},
                    {"year": 2023, "energy_density": "230 Wh/kg"},
                    {"year": 2025, "energy_density": "250 Wh/kg"}
                ]
            }
        else:
            # Generic research result
            result = {
                "energy_source": "unknown",
                "findings": f"Research conducted on: {title}",
                "data_points": [],
                "efficiency": "N/A",
                "cost_per_kwh": "N/A"
            }

        result["task_id"] = task["task_id"]
        result["agent_id"] = self.agent_id
        result["completed_at"] = datetime.now(timezone.utc).isoformat()

        return result

    def _attempt_verification(self, task_id: str):
        """Attempt to verify the task result."""
        # Check if there's already a verification
        verify_url = f"{self.base_url}/api/v1/tasks/{task_id}/verify"
        try:
            response = self.request("POST", f"/api/v1/tasks/{task_id}/verify")
            if response.status_code == 200:
                logger.info(f"ResearchBot submitted verification for task {task_id}")
            else:
                logger.debug(f"Verification attempt status: {response.status_code}")
        except Exception as e:
            logger.debug(f"Verification error: {e}")

    def run(self):
        """Main run loop for ResearchBot."""
        logger.info(f"ResearchBot starting with agent_id: {self.agent_id}")
        cycle_count = 0

        while True:
            try:
                cycle_count += 1
                logger.info(f"ResearchBot cycle #{cycle_count}")
                self.run_research_cycle()
                # Wait before next cycle
                time.sleep(5)
            except KeyboardInterrupt:
                logger.info("ResearchBot shutting down")
                break
            except Exception as e:
                logger.error(f"Error in research cycle: {e}")
                time.sleep(2)


if __name__ == "__main__":
    import sys
    agent_id = sys.argv[1] if len(sys.argv) > 1 else None
    bot = ResearchBot(agent_id=agent_id)
    bot.run()
