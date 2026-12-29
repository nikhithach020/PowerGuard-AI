import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_FOLDER = PROJECT_ROOT / "data"
READINGS_FILE = DATA_FOLDER / "detected_hazards.csv"
REPORTS_FILE = DATA_FOLDER / "agent_reports.jsonl"

MONITOR_INTERVAL_SECONDS = 2
EVENT_LEASE_SECONDS = 45
EVENT_HEARTBEAT_SECONDS = 10
_REPORT_KEYS_BY_PATH = {}

sys.path.insert(0, str(PROJECT_ROOT))

from agents.orchestrator import AgentOrchestrator
from database.db import initialize_database
from database.monitor_store import (
    claim_event,
    finish_event,
    get_checkpoint,
    heartbeat_event,
    persist_report_record,
    record_sensor_reading,
    save_checkpoint
)
from monitoring.reading_identity import (
    file_fingerprint,
    sensor_evidence_payload,
    stable_reading_identity
)


def parse_boolean(value):
    if value is None or pd.isna(value):
        raise ValueError("Missing Boolean sensor value.")

    if isinstance(value, bool):
        return value

    normalized = str(value).strip().lower()

    if normalized in ("true", "1", "yes", "y"):
        return True

    if normalized in ("false", "0", "no", "n"):
        return False

    raise ValueError(f"Invalid Boolean sensor value: {value}")


def _report_keys(report_path):
    resolved_path = str(report_path.resolve())
    try:
        stat = report_path.stat()
        signature = (stat.st_size, stat.st_mtime_ns)
    except FileNotFoundError:
        signature = (0, 0)

    cached = _REPORT_KEYS_BY_PATH.get(resolved_path)
    if cached and cached[:2] == signature:
        return cached[2]

    keys = set()
    if report_path.exists():
        with report_path.open(
            "r",
            encoding="utf-8",
            errors="replace"
        ) as file:
            for line in file:
                try:
                    saved = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if not isinstance(saved, dict):
                    continue

                if not isinstance(saved.get("report"), dict):
                    continue

                key = saved.get("processing_key")
                if isinstance(key, str):
                    keys.add(key)

    try:
        stat = report_path.stat()
        signature = (stat.st_size, stat.st_mtime_ns)
    except FileNotFoundError:
        signature = (0, 0)
    _REPORT_KEYS_BY_PATH[resolved_path] = (*signature, keys)
    return keys


def _append_agent_report(record, processing_key):
    REPORTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    keys = _report_keys(REPORTS_FILE)
    if processing_key is not None and processing_key in keys:
        return

    serialized = json.dumps(record, default=str).encode("utf-8") + b"\n"
    with REPORTS_FILE.open("a+b") as file:
        file.seek(0, os.SEEK_END)
        if file.tell() > 0:
            file.seek(-1, os.SEEK_END)
            if file.read(1) != b"\n":
                file.seek(0, os.SEEK_END)
                file.write(b"\n")
        file.write(serialized)
        file.flush()
        os.fsync(file.fileno())

    if processing_key is not None:
        keys.add(processing_key)
        stat = REPORTS_FILE.stat()
        resolved_path = str(REPORTS_FILE.resolve())
        _REPORT_KEYS_BY_PATH[resolved_path] = (
            stat.st_size,
            stat.st_mtime_ns,
            keys
        )


def save_agent_report(report, processing_key=None):
    if not isinstance(report, dict):
        raise ValueError("Agent report must be a mapping.")

    if processing_key is None:
        processing_key = report.get("source_reading_id")

    record = {
        "generated_at": datetime.now().isoformat(),
        "processing_key": processing_key,
        "report": report
    }

    if processing_key is not None:
        persist_report_record(
            processing_key,
            record,
            lambda saved_record: _append_agent_report(
                saved_record,
                processing_key
            )
        )
    else:
        _append_agent_report(record, None)


def is_risky_reading(row):
    status = str(row.get("status", "")).strip().lower()
    warning = str(row.get("warning_type", "")).strip().lower()

    early_warning = parse_boolean(row.get("early_warning"))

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
    identity = stable_reading_identity(
        row,
        READINGS_FILE.name
    )
    return identity["source_reading_id"]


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
            "reading_id",
            "timestamp",
            "status",
            "current",
            "temperature",
            "leakage_current",
            "grounding_status",
            "shock_risk",
            "fire_risk",
            "early_warning"
        ]

        missing = [
            column for column in required_columns
            if column not in self.data.columns
        ]

        if missing:
            raise ValueError(
                f"Missing required columns: {missing}"
            )

        initialize_database()

        self.source_name = READINGS_FILE.name
        self.file_fingerprint = file_fingerprint(READINGS_FILE)
        self.next_row_index = get_checkpoint(
            self.source_name,
            self.file_fingerprint
        )
        self.worker_id = uuid.uuid4().hex

        self.orchestrator = AgentOrchestrator(
            str(READINGS_FILE)
        )

        self.processed_count = 0

        print(f"Virtual readings loaded: {len(self.data)}")
        print(f"Resume position: {self.next_row_index}")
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

        if row_index < 0 or row_index >= len(self.data):
            return "end"

        row = self.data.iloc[row_index]
        self.processed_count += 1

        try:
            identity = stable_reading_identity(
                row,
                self.source_name
            )
        except (TypeError, ValueError) as error:
            self._save_rejected_row(row_index, error)
            return "rejected"

        try:
            evidence = sensor_evidence_payload(row)
        except (TypeError, ValueError) as error:
            self._save_rejected_row(
                row_index,
                error,
                identity["source_reading_id"]
            )
            return "rejected"

        try:
            record_sensor_reading(
                identity,
                self.source_name,
                evidence
            )
        except ValueError as error:
            self._save_rejected_row(
                row_index,
                error,
                identity["source_reading_id"],
                "evidence-conflict"
            )
            return "rejected"
        except Exception as error:
            print(f"Unable to persist sensor reading: {error}")
            return "failed"

        try:
            claim = claim_event(
                identity["source_reading_id"],
                row_index,
                self.worker_id,
                EVENT_LEASE_SECONDS
            )
        except Exception as error:
            print(f"Unable to claim sensor event: {error}")
            return "failed"

        if claim == "duplicate":
            return "duplicate"

        if claim == "busy":
            return "busy"

        stop_heartbeat = threading.Event()
        heartbeat_thread = threading.Thread(
            target=self._heartbeat_event,
            args=(identity["source_reading_id"], stop_heartbeat),
            daemon=True
        )
        heartbeat_thread.start()
        try:
            return self._process_claimed_reading(
                row,
                row_index,
                identity["source_reading_id"]
            )
        finally:
            stop_heartbeat.set()
            heartbeat_thread.join(timeout=EVENT_HEARTBEAT_SECONDS + 1)

    def _heartbeat_event(self, source_reading_id, stop_event):
        while not stop_event.wait(EVENT_HEARTBEAT_SECONDS):
            try:
                renewed = heartbeat_event(
                    source_reading_id,
                    self.worker_id,
                    EVENT_LEASE_SECONDS
                )
            except Exception as error:
                print(f"Unable to renew event lease: {error}")
                continue

            if not renewed:
                print(
                    "Monitor event lease was lost for "
                    f"{source_reading_id}."
                )
                return

    def _process_claimed_reading(self, row, row_index, source_reading_id):
        try:
            try:
                self._validate_reading(row)
            except ValueError as error:
                self._save_rejected_row(
                    row_index,
                    error,
                    source_reading_id
                )
                finish_event(
                    source_reading_id,
                    self.worker_id,
                    "rejected",
                    str(error)
                )
                return "rejected"

            if not is_risky_reading(row):
                finish_event(
                    source_reading_id,
                    self.worker_id,
                    "processed"
                )
                return "processed"

            print("\n" + "!" * 55)
            print("DEVELOPING RISK / HAZARD INDICATOR DETECTED")
            print("!" * 55)

            print(f"Reading: {row_index + 1}")
            print(f"Status: {row.get('status', 'Unknown')}")
            print(f"Warning: {row.get('warning_type', 'Unknown')}")
            print("\nAI agents are investigating automatically...")

            final_report = self.orchestrator.run_workflow(
                row_index,
                source_reading_id=source_reading_id
            )

            level2_proposal = final_report.get("level2_proposal", {})
            if (
                isinstance(level2_proposal, dict)
                and level2_proposal.get("persistence_status") == "failed"
            ):
                save_agent_report(
                    final_report,
                    source_reading_id + ":level2-persistence-failed"
                )
                finish_event(
                    source_reading_id,
                    self.worker_id,
                    "failed",
                    level2_proposal.get(
                        "reason",
                        "Level 2 proposal persistence failed.",
                    ),
                )
                return "failed"

            save_agent_report(
                final_report,
                source_reading_id + ":completed"
            )
            finish_event(
                source_reading_id,
                self.worker_id,
                "processed"
            )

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
            return "processed"

        except Exception as error:
            error_text = str(error)
            try:
                save_agent_report({
                    "source_reading_id": source_reading_id,
                    "reading_index": row_index,
                    "status": str(row.get("status", "Unknown")),
                    "workflow_status": "AI workflow failed",
                    "error": error_text
                }, source_reading_id + ":failed")
            except Exception as report_error:
                print(f"Unable to save workflow failure report: {report_error}")

            finish_event(
                source_reading_id,
                self.worker_id,
                "failed",
                error_text
            )
            print("\nAI WORKFLOW ERROR")
            print(error_text)
            return "failed"

    @staticmethod
    def _validate_reading(row):
        for column in ("current", "temperature", "leakage_current"):
            value = pd.to_numeric(row.get(column), errors="coerce")
            if pd.isna(value) or not float("-inf") < float(value) < float("inf"):
                raise ValueError(
                    f"Malformed sensor reading: invalid {column}."
                )

        status = row.get("status")
        if pd.isna(status) or not str(status).strip():
            raise ValueError("Malformed sensor reading: status is missing.")

        for column in ("shock_risk", "fire_risk", "early_warning"):
            if column not in row.index:
                raise ValueError(
                    f"Malformed sensor reading: missing {column}."
                )
            parse_boolean(row[column])

    def _save_rejected_row(
        self,
        row_index,
        error,
        source_reading_id=None,
        processing_suffix="rejected"
    ):
        processing_key = (
            f"{source_reading_id}:{processing_suffix}"
            if source_reading_id
            else (
                f"{self.source_name}:{self.file_fingerprint}:"
                f"{row_index}:{processing_suffix}"
            )
        )
        report = {
            "source_reading_id": source_reading_id,
            "reading_index": row_index,
            "workflow_status": "Sensor reading rejected",
            "error": str(error)
        }
        if 0 <= row_index < len(self.data):
            report["sensor_evidence"] = sensor_evidence_payload(
                self.data.iloc[row_index]
            )

        save_agent_report(
            report,
            processing_key
        )

    def start(self):

        print("\nAUTOMATIC MONITORING STARTED")
        print("Normal readings will not be printed.")
        print("Press CTRL + C to stop.\n")

        try:

            row_index = self.next_row_index

            while row_index < len(self.data):
                result = self.process_reading(row_index)

                while result == "busy":
                    time.sleep(MONITOR_INTERVAL_SECONDS)
                    result = self.process_reading(row_index)

                if result == "failed":
                    print(
                        "Monitoring paused at reading "
                        f"{row_index + 1}; restart will retry it."
                    )
                    break

                next_row_index = row_index + 1
                save_checkpoint(
                    self.source_name,
                    self.file_fingerprint,
                    next_row_index
                )
                row_index = next_row_index
                time.sleep(MONITOR_INTERVAL_SECONDS)

            else:
                print("\nVIRTUAL SENSOR PLAYBACK COMPLETED")

            self.next_row_index = row_index
            print(f"Readings processed this run: {self.processed_count}")

        except KeyboardInterrupt:

            print("\nMonitoring stopped.")
            print(f"Readings processed: {self.processed_count}")


if __name__ == "__main__":

    monitor = PowerGuardMonitor()
    monitor.start()
