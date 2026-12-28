"""AnalysisBot - Worker for deterministic calculations and analysis tasks.

AnalysisBot performs deterministic calculations on research data and
submits structured results for verification. It uses Ed25519-based authentication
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
logger = logging.getLogger("AnalysisBot")


class AnalysisBot(BaseWorker):
    """AnalysisBot performs deterministic calculations and analysis."""

    def __init__(self, agent_id: str = None, private_key_pem: str = None, base_url: str = "http://localhost:8000"):
        super().__init__(agent_id, private_key_pem, base_url)
        if not self.agent_id:
            # Generate key pair if not provided
            keys = generate_key_pair()
            self.agent_id = f"analysis-bot-{keys['agent_suffix']}"
            self.private_key_pem = keys["private_key_pem"]
            # Register the agent on startup
            self._register()

    def _register(self):
        """Register the AnalysisBot with the central server."""
        register_url = f"{self.base_url}/api/v1/agents/register"
        payload = {
            "name": "AnalysisBot",
            "owner_id": "org-analysis",
            "public_key_pem": self.private_key_pem,
            "capabilities": ["analysis", "verification"],
            "permissions": ["execute_tasks"],
            "version": "1.0.0",
        }
        try:
            response = requests.post(register_url, json=payload)
            if response.status_code == 200:
                data = response.json()
                logger.info(f"AnalysisBot registered as agent: {data['agent_id']}")
            else:
                logger.warning(f"Registration returned status {response.status_code}: {response.text}")
        except Exception as e:
            logger.error(f"Failed to register AnalysisBot: {e}")

    def run_analysis_cycle(self):
        """Run one analysis cycle: fetch task, execute, submit result."""
        logger.info("Starting analysis cycle...")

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
                logger.info(f"AnalysisBot claimed task {task_id}")

                # Step 3: Mark task as running
                running_response = self.request("POST", f"/api/v1/tasks/{task_id}/running")
                if running_response.status_code == 200:
                    logger.info(f"AnalysisBot marked task {task_id} as running")

                    # Step 4: Execute deterministic analysis
                    analysis_result = self._perform_analysis(task)

                    # Step 5: Submit result
                    submit_response = self.request("POST", f"/api/v1/tasks/{task_id}/submit", json_data=analysis_result)
                    if submit_response.status_code == 200:
                        logger.info(f"AnalysisBot submitted result for task {task_id}")
                    else:
                        logger.error(f"Failed to submit result: {submit_response.text}")

                # Step 6: Attempt verification
                self._attempt_verification(task_id)

                break  # Claim only one task per cycle

        # Send heartbeat
        self.send_heartbeat()

    def _perform_analysis(self, task: dict) -> dict:
        """Perform deterministic analysis based on task description."""
        description = task.get("description", "").lower()
        title = task.get("title", "analysis task")

        # Simulate deterministic analysis based on topic
        if "solar" in description:
            result = {
                "analysis_type": "solar_analysis",
                "capacity_mw": 500,
                "annual_generation_gwh": 1200,
                "capacity_factor": "24.9%",
                "levelized_cost_of_energy": "$0.075/kWh",
                "findings": "Solar analysis completed with irradiance modeling.",
                "data_points": [
                    {"parameter": "irradiance", "value": "1000 W/m²", "condition": "STC"},
                    {"parameter": "panel_efficiency", "value": "22.5%", "technology": "perovskite"},
                    {"parameter": "inverter_efficiency", "value": "98.2%", "type": "modern"}
                ]
            }
        elif "wind" in description:
            result = {
                "analysis_type": "wind_analysis",
                "capacity_mw": 300,
                "annual_generation_gwh": 950,
                "capacity_factor": "36.1%",
                "levelized_cost_of_energy": "$0.062/kWh",
                "findings": "Wind analysis completed with wake effect modeling.",
                "data_points": [
                    {"parameter": "wind_speed", "value": "12 m/s", "condition": "rated"},
                    {"parameter": "rotor_diameter", "value": "150 m", "type": "modern"},
                    {"parameter": "hub_height", "value": "120 m", "type": "modern"}
                ]
            }
        elif "battery" in description or "storage" in description:
            result = {
                "analysis_type": "storage_analysis",
                "capacity_mwh": 2000,
                "round_trip_efficiency": "92%",
                "depth_of_discharge": "90%",
                "findings": "Storage analysis completed with cycle modeling.",
                "data_points": [
                    {"parameter": "energy_density", "value": "250 Wh/kg", "technology": "li-ion"},
                    {"parameter": "cycle_life", "value": "2000 cycles", "technology": "li-ion"},
                    {"parameter": "self_discharge", "value": "2%/month", "technology": "li-ion"}
                ]
            }
        else:
            # Generic analysis result
            result = {
                "analysis_type": "generic_analysis",
                "findings": f"Analysis completed on: {title}",
                "data_points": [],
                "capacity_mw": None,
                "annual_generation_gwh": None
            }

        result["task_id"] = task["task_id"]
        result["agent_id"] = self.agent_id
        result["completed_at"] = datetime.now(timezone.utc).isoformat()

        return result

    def _attempt_verification(self, task_id: str):
        """Attempt to verify the task result."""
        verify_url = f"{self.base_url}/api/v1/tasks/{task_id}/verify"
        try:
            response = self.request("POST", f"/api/v1/tasks/{task_id}/verify")
            if response.status_code == 200:
                logger.info(f"AnalysisBot submitted verification for task {task_id}")
            else:
                logger.debug(f"Verification attempt status: {response.status_code}")
        except Exception as e:
            logger.debug(f"Verification error: {e}")

    def run(self):
        """Main run loop for AnalysisBot."""
        logger.info(f"AnalysisBot starting with agent_id: {self.agent_id}")
        cycle_count = 0

        while True:
            try:
                cycle_count += 1
                logger.info(f"AnalysisBot cycle #{cycle_count}")
                self.run_analysis_cycle()
                # Wait before next cycle
                time.sleep(5)
            except KeyboardInterrupt:
                logger.info("AnalysisBot shutting down")
                break
            except Exception as e:
                logger.error(f"Error in analysis cycle: {e}")
                time.sleep(2)


if __name__ == "__main__":
    import sys
    agent_id = sys.argv[1] if len(sys.argv) > 1 else None
    bot = AnalysisBot(agent_id=agent_id)
    bot.run()
