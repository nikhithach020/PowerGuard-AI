
import json
import sys
import time
from pathlib import Path
from datetime import datetime

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_FOLDER = PROJECT_ROOT / "data"
READINGS_FILE = DATA_FOLDER / "detected_hazards.csv"
REPORTS_FILE = DATA_FOLDER / "agent_reports.jsonl"

MONITOR_INTERVAL_SECONDS = 2

sys.path.insert(0, str(PROJECT_ROOT))

from agents.orchestrator import AgentOrchestrator


def parse_boolean(value):
    if isinstance(value, bool):
        return value

    if pd.isna(value):
        return False

    return str(value).strip().lower() in (
        "true", "1", "yes", "y"
    )


def save_agent_report(report):
    REPORTS_FILE.parent.mkdir(parents=True, exist_ok=True)

    record = {
        "generated_at": datetime.now().isoformat(),
        "report": report
    }

    with open(REPORTS_FILE, "a", encoding="utf-8") as file:
        file.write(json.dumps(record, default=str) + "\n")


def is_risky_reading(row):
    status = str(row.get("status", "")).strip().lower()
    warning = str(row.get("warning_type", "")).strip().lower()

    early_warning = parse_boolean(
        row.get("early_warning", False)
    )

    risky_statuses = (
        "fire hazard",
        "shock hazard",
        "combined hazard"
    )

    risky_warnings = (
        "developing hazard",
        "fire hazard",
        "shock hazard",
        "combined hazard"
    )

    return (
        status in risky_statuses
        or warning in risky_warnings
        or early_warning
    )


def get_event_key(row):
    return "|".join([
        str(row.get("scenario", "unknown")),
        str(row.get("status", "unknown")),
        str(row.get("warning_type", "unknown"))
    ])


class PowerGuardMonitor:

    def __init__(self):

        print("\n" + "=" * 55)
        print("       POWERGUARD AI AUTOMATIC MONITOR")
        print("=" * 55)

        if not READINGS_FILE.exists():
            raise FileNotFoundError(
                "detected_hazards.csv not found. "
                "Run the detection script first."
            )

        self.data = pd.read_csv(READINGS_FILE)

        if self.data.empty:
            raise ValueError("No sensor readings available.")

        required_columns = [
            "scenario",
            "status",
            "current",
            "temperature",
            "leakage_current",
            "grounding_status",
            "shock_risk",
            "fire_risk"
        ]

        missing = [
            column for column in required_columns
            if column not in self.data.columns
        ]

        if missing:
            raise ValueError(
                f"Missing required columns: {missing}"
            )

        self.orchestrator = AgentOrchestrator(
            str(READINGS_FILE)
        )

        self.last_event_key = None
        self.processed_count = 0

        print(f"Virtual readings loaded: {len(self.data)}")
        print("AI agents initialized.")
        print("Monitoring is active.")
        print("=" * 55)

    def refresh_agents(self):

        latest_data = pd.read_csv(READINGS_FILE)

        self.orchestrator.investigation_agent.df = latest_data
        self.orchestrator.diagnosis_agent.df = latest_data

        self.data = latest_data

    def process_reading(self, row_index):

        self.refresh_agents()

        if row_index >= len(self.data):
            return

        row = self.data.iloc[row_index]
        self.processed_count += 1

        # Normal readings are processed silently.
        if not is_risky_reading(row):
            return

        event_key = get_event_key(row)

        # Avoid repeatedly investigating the same condition.
        if event_key == self.last_event_key:
            return

        self.last_event_key = event_key

        print("\n" + "!" * 55)
        print("DEVELOPING RISK / HAZARD INDICATOR DETECTED")
        print("!" * 55)

        print(f"Reading: {row_index + 1}")
        print(f"Status: {row.get('status', 'Unknown')}")
        print(f"Warning: {row.get('warning_type', 'Unknown')}")
        print("\nAI agents are investigating automatically...")

        try:

            final_report = self.orchestrator.run_workflow(
                row_index
            )

            save_agent_report(final_report)

            print("\nAI INVESTIGATION COMPLETED")
            print("-" * 40)

            print(
                "Decision:",
                final_report.get(
                    "orchestrator_decision",
                    "Not available"
                )
            )

            print(
                "Workflow:",
                final_report.get(
                    "workflow_status",
                    "Not available"
                )
            )

            print(
                "Review rounds:",
                final_report.get("review_rounds", 0)
            )

            print(
                "Alert:",
                final_report.get(
                    "alert",
                    "No alert information available"
                )
            )

            print(f"\nFull report saved: {REPORTS_FILE}")

        except Exception as error:

            print("\nAI WORKFLOW ERROR")
            print(str(error))

            save_agent_report({
                "reading_index": row_index,
                "status": str(row.get("status", "Unknown")),
                "workflow_status": "AI workflow failed",
                "error": str(error)
            })

    def start(self):

        print("\nAUTOMATIC MONITORING STARTED")
        print("Normal readings will not be printed.")
        print("Press CTRL + C to stop.\n")

        try:

            for row_index in range(len(self.data)):

                self.process_reading(row_index)

                time.sleep(MONITOR_INTERVAL_SECONDS)

            print("\nVIRTUAL SENSOR PLAYBACK COMPLETED")
            print(f"Total readings processed: {self.processed_count}")

        except KeyboardInterrupt:

            print("\nMonitoring stopped.")
            print(f"Readings processed: {self.processed_count}")


if __name__ == "__main__":

    monitor = PowerGuardMonitor()
    monitor.start()
