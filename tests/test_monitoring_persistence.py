import sqlite3
import json
import time

import pandas as pd
import pytest

import database.db as db
import database.monitor_store as monitor_store
import monitoring.monitor_service as monitor_service
from agents.diagnosis_agent import DiagnosisAgent
from agents.investigation_agent import InvestigationAgent
from database.alert_service import (
    generate_alert,
    get_alert_history
)
from monitoring.reading_identity import (
    sensor_evidence_payload,
    stable_reading_identity
)


def use_test_database(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "isolated.sqlite")
    db.initialize_database()


def sample_row(reading_id=1, timestamp="2026-12-22 10:00:00"):
    return pd.Series({
        "reading_id": reading_id,
        "timestamp": timestamp,
        "scenario": "not_sensor_evidence",
        "status": "Fire Hazard",
        "current": 18.0,
        "temperature": 70.0,
        "leakage_current": 1.0,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
        "warning_type": "Fire Hazard",
        "trend_evidence": "No developing trend detected"
    })


def test_sensor_reading_storage_is_idempotent_and_rejects_identity_conflicts(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    row = sample_row()
    identity = stable_reading_identity(row, "detected_hazards.csv")
    float_id_row = row.copy()
    float_id_row["reading_id"] = float(row["reading_id"])
    assert stable_reading_identity(
        float_id_row,
        "detected_hazards.csv"
    ) == identity
    evidence = sensor_evidence_payload(row)

    assert monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        evidence
    ) is True
    assert monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        evidence
    ) is False

    changed_evidence = dict(evidence, current=19.0)
    with pytest.raises(ValueError, match="different evidence"):
        monitor_store.record_sensor_reading(
            identity,
            "detected_hazards.csv",
            changed_evidence
        )

    connection = db.get_connection()
    count = connection.execute(
        "SELECT COUNT(*) FROM sensor_readings"
    ).fetchone()[0]
    connection.close()
    assert count == 1


def test_sensor_evidence_canonicalizes_equivalent_numbers_but_detects_changes(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    row = sample_row()
    identity = stable_reading_identity(row, "detected_hazards.csv")

    text_numbers = row.copy()
    text_numbers["current"] = "18.0"
    integer_numbers = row.copy()
    integer_numbers["current"] = 18

    evidence = sensor_evidence_payload(row)
    assert evidence["reading_id"] == 1

    assert monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        evidence
    ) is True
    assert monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(text_numbers)
    ) is False
    assert monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(integer_numbers)
    ) is False

    changed = row.copy()
    changed["current"] = 18.1
    with pytest.raises(ValueError, match="different evidence"):
        monitor_store.record_sensor_reading(
            identity,
            "detected_hazards.csv",
            sensor_evidence_payload(changed)
        )


def test_missing_or_invalid_risk_booleans_are_rejected():
    for value in (None, pd.NA, float("nan"), "unknown"):
        with pytest.raises(ValueError):
            monitor_service.parse_boolean(value)
        with pytest.raises(ValueError):
            InvestigationAgent.parse_boolean(
                InvestigationAgent.__new__(InvestigationAgent),
                value
            )
        with pytest.raises(ValueError):
            DiagnosisAgent.parse_boolean(
                DiagnosisAgent.__new__(DiagnosisAgent),
                value
            )

    row = sample_row()
    row["fire_risk"] = pd.NA
    with pytest.raises(ValueError, match="Missing Boolean"):
        monitor_service.PowerGuardMonitor._validate_reading(row)
    with pytest.raises(ValueError, match="missing early_warning"):
        monitor_service.PowerGuardMonitor._validate_reading(
            sample_row().drop("early_warning")
        )


def test_checkpoint_persists_and_resets_only_for_a_changed_source(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "isolated.sqlite")
    connection = sqlite3.connect(db.DB_PATH)
    connection.execute(
        """
        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE alerts (
            alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
            reading_id INTEGER,
            alert_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE monitor_checkpoints (
            source_name TEXT PRIMARY KEY,
            file_fingerprint TEXT NOT NULL,
            next_row_index INTEGER NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        INSERT INTO monitor_checkpoints
            (source_name, file_fingerprint, next_row_index)
        VALUES (?, ?, ?)
        """,
        ("readings.csv", "hash-a", 5)
    )
    connection.execute(
        """
        CREATE TABLE monitor_events (
            source_reading_id TEXT PRIMARY KEY,
            row_index INTEGER NOT NULL,
            status TEXT NOT NULL,
            worker_pid INTEGER,
            error TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        INSERT INTO users (full_name, email, password_hash)
        VALUES (?, ?, ?)
        """,
        ("Existing User", "existing@example.test", "existing-hash")
    )
    connection.execute(
        """
        INSERT INTO alerts (alert_type, severity, message)
        VALUES (?, ?, ?)
        """,
        ("Existing Alert", "Low", "Preserve this record")
    )
    connection.commit()
    connection.close()

    db.initialize_database()

    connection = db.get_connection()
    user_count = connection.execute(
        "SELECT COUNT(*) FROM users WHERE email = ?",
        ("existing@example.test",)
    ).fetchone()[0]
    alert_count = connection.execute(
        "SELECT COUNT(*) FROM alerts WHERE alert_type = ?",
        ("Existing Alert",)
    ).fetchone()[0]
    alert_columns = {
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(alerts)"
        ).fetchall()
    }
    checkpoint_columns = {
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(monitor_checkpoints)"
        ).fetchall()
    }
    event_columns = {
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(monitor_events)"
        ).fetchall()
    }
    connection.close()
    assert user_count == 1
    assert alert_count == 1
    assert "source_reading_id" in alert_columns
    assert "checkpoint_version" in checkpoint_columns
    assert {"worker_id", "lease_until"}.issubset(event_columns)

    assert monitor_store.get_checkpoint("readings.csv", "hash-a") == 0
    monitor_store.save_checkpoint("readings.csv", "hash-a", 5)
    assert monitor_store.get_checkpoint("readings.csv", "hash-a") == 5

    assert monitor_store.get_checkpoint("readings.csv", "hash-b") == 0
    assert monitor_store.get_checkpoint("readings.csv", "hash-b") == 0


def test_legacy_failed_and_incomplete_reports_do_not_advance_checkpoint(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    report_path = tmp_path / "legacy_reports.jsonl"
    records = [
        {"report": {"reading_index": 3, "workflow_status": "Completed"}},
        {"report": {"reading_index": 8, "workflow_status": "AI workflow failed"}},
        {"report": {"reading_index": 10}},
        ["valid JSON but not a report object"]
    ]
    report_path.write_text(
        "\n".join(json.dumps(record) for record in records)
        + "\nnot-json\n",
        encoding="utf-8"
    )

    monkeypatch.setattr(monitor_service, "REPORTS_FILE", report_path)
    connection = db.get_connection()
    connection.execute(
        """
        INSERT INTO monitor_checkpoints
            (
                source_name,
                file_fingerprint,
                next_row_index,
                checkpoint_version
            )
        VALUES (?, ?, ?, 0)
        """,
        ("readings.csv", "dataset-hash", 11)
    )
    connection.commit()
    connection.close()

    assert monitor_store.get_checkpoint("readings.csv", "dataset-hash") == 0
    assert monitor_store.get_checkpoint("readings.csv", "dataset-hash") == 0
    assert monitor_store.get_checkpoint("new-readings.csv", "dataset-hash") == 0


def test_event_leases_reject_concurrent_claims_and_reclaim_stale_owners(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    row = sample_row()
    identity = stable_reading_identity(row, "detected_hazards.csv")
    monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(row)
    )

    assert monitor_store.claim_event(
        identity["source_reading_id"], 0, "worker-one"
    ) == "claimed"
    assert monitor_store.claim_event(
        identity["source_reading_id"], 0, "worker-two"
    ) == "busy"

    assert monitor_store.heartbeat_event(
        identity["source_reading_id"],
        "worker-one"
    ) is True
    connection = db.get_connection()
    connection.execute(
        """
        UPDATE monitor_events
        SET lease_until = ?
        WHERE source_reading_id = ?
        """,
        (time.time() - 1, identity["source_reading_id"])
    )
    connection.commit()
    connection.close()

    assert monitor_store.claim_event(
        identity["source_reading_id"], 0, "worker-two"
    ) == "claimed"
    with pytest.raises(ValueError, match="no longer owned"):
        monitor_store.finish_event(
            identity["source_reading_id"],
            "worker-one",
            "processed"
        )
    monitor_store.finish_event(
        identity["source_reading_id"],
        "worker-two",
        "processed"
    )
    assert monitor_store.claim_event(
        identity["source_reading_id"], 0, "worker-three"
    ) == "duplicate"


def test_alert_is_linked_and_repeated_generation_returns_existing_alert(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    row = sample_row()
    identity = stable_reading_identity(row, "detected_hazards.csv")
    monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(row)
    )
    report = {
        "status": "Fire Hazard",
        "orchestrator_decision": "Assessment accepted"
    }

    first = generate_alert(
        report,
        source_reading_id=identity["source_reading_id"]
    )
    second = generate_alert(
        report,
        source_reading_id=identity["source_reading_id"]
    )
    with pytest.raises(ValueError, match="different aggregate alert"):
        generate_alert(
            {
                "status": "Shock Hazard",
                "orchestrator_decision": "Assessment accepted"
            },
            source_reading_id=identity["source_reading_id"]
        )

    assert first["alert_id"] == second["alert_id"]
    assert first["source_reading_id"] == identity["source_reading_id"]
    assert second["duplicate"] is True
    assert get_alert_history(limit=10)[0]["source_reading_id"] == (
        identity["source_reading_id"]
    )

    connection = db.get_connection()
    alert_rows = connection.execute(
        """
        SELECT reading_id, source_reading_id
        FROM alerts
        """
    ).fetchall()
    connection.close()

    assert len(alert_rows) == 1
    assert alert_rows[0]["reading_id"] is None
    assert (
        alert_rows[0]["source_reading_id"]
        == identity["source_reading_id"]
    )


class FakeOrchestrator:
    calls = []
    fail_next = False

    def __init__(self, data_path):
        self.data_path = data_path
        self.investigation_agent = type("Agent", (), {"df": None})()
        self.diagnosis_agent = type("Agent", (), {"df": None})()

    def run_workflow(self, row_index, source_reading_id=None):
        self.calls.append(source_reading_id)
        if FakeOrchestrator.fail_next:
            FakeOrchestrator.fail_next = False
            raise RuntimeError("Temporary workflow failure")
        return {
            "source_reading_id": source_reading_id,
            "reading_index": row_index,
            "workflow_status": "Completed"
        }


def test_legacy_reports_do_not_skip_rows_on_first_checkpoint(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    dataset_path = tmp_path / "detected_hazards.csv"
    pd.DataFrame([
        sample_row(1, "2026-12-22 10:00:00").to_dict(),
        sample_row(2, "2026-12-22 10:01:00").to_dict()
    ]).to_csv(dataset_path, index=False)
    report_path = tmp_path / "legacy_reports.jsonl"
    report_path.write_text(
        "\n".join([
            json.dumps({
                "report": {
                    "reading_index": 0,
                    "workflow_status": "AI workflow failed"
                }
            }),
            json.dumps({"report": {"reading_index": 1}}),
            "{malformed"
        ]),
        encoding="utf-8"
    )

    monkeypatch.setattr(monitor_service, "READINGS_FILE", dataset_path)
    monkeypatch.setattr(monitor_service, "REPORTS_FILE", report_path)
    monkeypatch.setattr(
        monitor_service,
        "AgentOrchestrator",
        FakeOrchestrator
    )

    monitor = monitor_service.PowerGuardMonitor()
    assert monitor.next_row_index == 0


def test_missing_risk_flag_is_rejected_not_checkpointed_as_normal(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    FakeOrchestrator.calls = []
    dataset_path = tmp_path / "detected_hazards.csv"
    row = sample_row().to_dict()
    row["fire_risk"] = None
    pd.DataFrame([row]).to_csv(dataset_path, index=False)
    report_path = tmp_path / "agent_reports.jsonl"

    monkeypatch.setattr(monitor_service, "READINGS_FILE", dataset_path)
    monkeypatch.setattr(monitor_service, "REPORTS_FILE", report_path)
    monkeypatch.setattr(
        monitor_service,
        "AgentOrchestrator",
        FakeOrchestrator
    )
    monkeypatch.setattr(monitor_service, "MONITOR_INTERVAL_SECONDS", 0)

    monitor = monitor_service.PowerGuardMonitor()
    monitor.start()

    assert monitor.next_row_index == 1
    assert FakeOrchestrator.calls == []
    report = json.loads(report_path.read_text(encoding="utf-8").splitlines()[0])
    assert report["report"]["workflow_status"] == "Sensor reading rejected"
    assert "Missing Boolean" in report["report"]["error"]
    assert report["report"]["sensor_evidence"]["fire_risk"] is None

    connection = db.get_connection()
    event = connection.execute(
        "SELECT status FROM monitor_events"
    ).fetchone()
    checkpoint = connection.execute(
        "SELECT next_row_index FROM monitor_checkpoints"
    ).fetchone()[0]
    connection.close()
    assert event["status"] == "rejected"
    assert checkpoint == 1


def test_workflow_stage_result_is_reused_after_restart(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    row = sample_row()
    identity = stable_reading_identity(row, "detected_hazards.csv")
    monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(row)
    )

    calls = []

    def operation():
        calls.append("called")
        return {"ai_status": "Completed", "evidence": ["sensor"]}

    result = monitor_service.AgentOrchestrator._run_persisted_stage(
        identity["source_reading_id"],
        "initial_investigation",
        operation
    )
    recovered = monitor_service.AgentOrchestrator._run_persisted_stage(
        identity["source_reading_id"],
        "initial_investigation",
        lambda: pytest.fail("completed stage should not run again")
    )

    assert result == recovered
    assert calls == ["called"]


def test_orchestrator_reuses_completed_gemini_stages_after_restart(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    row = sample_row()
    identity = stable_reading_identity(row, "detected_hazards.csv")
    monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(row)
    )

    class StubInvestigation:
        def __init__(self):
            self.df = pd.DataFrame([{}])
            self.calls = 0

        def refresh_data(self):
            pass

        def investigate(self, row_index, **kwargs):
            self.calls += 1
            return {
                "ai_status": "Success",
                "scenario": "simulator-label",
                "status": "Fire Hazard",
                "evidence": ["sensor evidence"]
            }

    class StubDiagnosis:
        def __init__(self):
            self.df = pd.DataFrame([{}])
            self.calls = 0

        def refresh_data(self):
            pass

        def diagnose(self, row_index, **kwargs):
            self.calls += 1
            return {
                "ai_status": "Success",
                "possible_causes": ["Possible overload"],
                "supporting_evidence": ["sensor evidence"]
            }

    class StubConfidence:
        def __init__(self):
            self.calls = 0

        def assess(self, investigation, diagnosis):
            self.calls += 1
            return {
                "ai_status": "Success",
                "decision": "accept_current_assessment",
                "reasoning": "Evidence supports the current assessment."
            }

    orchestrator = monitor_service.AgentOrchestrator.__new__(
        monitor_service.AgentOrchestrator
    )
    orchestrator.investigation_agent = StubInvestigation()
    orchestrator.diagnosis_agent = StubDiagnosis()
    orchestrator.confidence_agent = StubConfidence()

    first = orchestrator.run_workflow(
        0,
        source_reading_id=identity["source_reading_id"]
    )
    recovered = orchestrator.run_workflow(
        0,
        source_reading_id=identity["source_reading_id"]
    )

    assert first["alert"]["alert_id"] == recovered["alert"]["alert_id"]
    assert orchestrator.investigation_agent.calls == 1
    assert orchestrator.diagnosis_agent.calls == 1
    assert orchestrator.confidence_agent.calls == 1

    connection = db.get_connection()
    alert_count = connection.execute(
        "SELECT COUNT(*) FROM alerts"
    ).fetchone()[0]
    stage_count = connection.execute(
        """
        SELECT COUNT(*)
        FROM workflow_stages
        WHERE source_reading_id = ?
        """,
        (identity["source_reading_id"],)
    ).fetchone()[0]
    connection.close()
    assert alert_count == 1
    assert stage_count == 4


def test_crash_after_alert_insert_recovers_without_duplicate_alert(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    row = sample_row()
    identity = stable_reading_identity(row, "detected_hazards.csv")
    monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(row)
    )

    assert monitor_store.claim_event(
        identity["source_reading_id"], 0, "worker-one"
    ) == "claimed"
    report = {
        "status": "Fire Hazard",
        "orchestrator_decision": "Assessment accepted"
    }
    first = generate_alert(
        report,
        source_reading_id=identity["source_reading_id"]
    )

    connection = db.get_connection()
    connection.execute(
        """
        UPDATE monitor_events
        SET lease_until = ?
        WHERE source_reading_id = ?
        """,
        (time.time() - 1, identity["source_reading_id"])
    )
    connection.commit()
    connection.close()

    assert monitor_store.claim_event(
        identity["source_reading_id"], 0, "worker-two"
    ) == "claimed"
    recovered = generate_alert(
        report,
        source_reading_id=identity["source_reading_id"]
    )
    monitor_store.finish_event(
        identity["source_reading_id"],
        "worker-two",
        "processed"
    )

    assert recovered["alert_id"] == first["alert_id"]
    assert recovered["duplicate"] is True
    assert len(get_alert_history(limit=10)) == 1


def test_report_append_recovery_and_malformed_history_are_safe(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    row = sample_row()
    identity = stable_reading_identity(row, "detected_hazards.csv")
    monitor_store.record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(row)
    )
    report_path = tmp_path / "reports.jsonl"
    report_path.write_bytes(
        b"not-json\n[]\n{\"report\": []}\n{\"partial\": "
    )
    monkeypatch.setattr(monitor_service, "REPORTS_FILE", report_path)
    monitor_service._REPORT_KEYS_BY_PATH.clear()

    key = identity["source_reading_id"] + ":completed"
    assert monitor_store.claim_event(
        identity["source_reading_id"], 0, "worker-one"
    ) == "claimed"
    monitor_service.save_agent_report(
        {"source_reading_id": identity["source_reading_id"]},
        key
    )

    connection = db.get_connection()
    connection.execute(
        """
        UPDATE monitor_events
        SET lease_until = ?
        WHERE source_reading_id = ?
        """,
        (time.time() - 1, identity["source_reading_id"])
    )
    connection.commit()
    connection.close()
    assert monitor_store.claim_event(
        identity["source_reading_id"], 0, "worker-two"
    ) == "claimed"

    monitor_service._REPORT_KEYS_BY_PATH.clear()
    monitor_service.save_agent_report(
        {
            "source_reading_id": identity["source_reading_id"],
            "replacement": True
        },
        key
    )
    monitor_store.finish_event(
        identity["source_reading_id"],
        "worker-two",
        "processed"
    )

    lines = report_path.read_text(encoding="utf-8").splitlines()
    valid_records = []
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            valid_records.append(record)

    target_records = [
        record for record in valid_records
        if record.get("processing_key") == key
    ]
    assert len(target_records) == 1
    assert target_records[0]["report"].get("replacement") is None


def test_monitor_resumes_checkpoint_and_deduplicates_replayed_rows(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    FakeOrchestrator.calls = []
    dataset_path = tmp_path / "detected_hazards.csv"
    rows = pd.DataFrame([
        sample_row(1, "2026-12-22 10:00:00").to_dict(),
        sample_row(2, "2026-12-22 10:01:00").to_dict(),
        sample_row(2, "2026-12-22 10:01:00").to_dict(),
        sample_row(3, "2026-12-22 10:02:00").to_dict(),
        sample_row(4, "2026-12-22 10:03:00").to_dict()
    ])
    rows["current"] = rows["current"].astype(object)
    rows.loc[3, "current"] = "invalid"
    rows.loc[0, ["status", "warning_type"]] = ["Normal", "No Warning"]
    rows.loc[0, ["shock_risk", "fire_risk"]] = [False, False]
    rows.loc[1:, ["status", "warning_type"]] = ["Fire Hazard", "Fire Hazard"]
    rows.loc[1:, "fire_risk"] = True
    rows.to_csv(dataset_path, index=False)

    monkeypatch.setattr(monitor_service, "READINGS_FILE", dataset_path)
    monkeypatch.setattr(
        monitor_service,
        "REPORTS_FILE",
        tmp_path / "agent_reports.jsonl"
    )
    monkeypatch.setattr(
        monitor_service,
        "AgentOrchestrator",
        FakeOrchestrator
    )
    monkeypatch.setattr(
        monitor_service,
        "MONITOR_INTERVAL_SECONDS",
        0
    )

    first_monitor = monitor_service.PowerGuardMonitor()
    assert first_monitor.process_reading(0) == "processed"
    monitor_store.save_checkpoint(
        first_monitor.source_name,
        first_monitor.file_fingerprint,
        1
    )

    restarted_monitor = monitor_service.PowerGuardMonitor()
    assert restarted_monitor.next_row_index == 1
    restarted_monitor.start()

    assert len(FakeOrchestrator.calls) == 2
    assert len(set(FakeOrchestrator.calls)) == 2

    connection = db.get_connection()
    readings = connection.execute(
        "SELECT COUNT(*) FROM sensor_readings"
    ).fetchone()[0]
    processed = connection.execute(
        "SELECT COUNT(*) FROM monitor_events WHERE status = 'processed'"
    ).fetchone()[0]
    checkpoint = connection.execute(
        """
        SELECT next_row_index
        FROM monitor_checkpoints
        WHERE source_name = 'detected_hazards.csv'
        """
    ).fetchone()[0]
    connection.close()

    assert readings == 4
    assert processed == 3
    assert checkpoint == 5

    connection = db.get_connection()
    connection.close()
    report_lines = (tmp_path / "agent_reports.jsonl").read_text(
        encoding="utf-8"
    ).splitlines()
    rejected_reports = [
        json.loads(line)
        for line in report_lines
        if json.loads(line)["report"].get("workflow_status")
        == "Sensor reading rejected"
    ]
    assert len(rejected_reports) == 1

    rows.loc[3, "current"] = 17.0
    rows.to_csv(dataset_path, index=False)
    corrected_monitor = monitor_service.PowerGuardMonitor()
    assert corrected_monitor.next_row_index == 0
    corrected_monitor.start()

    assert len(FakeOrchestrator.calls) == 2
    connection = db.get_connection()
    readings_after_correction = connection.execute(
        "SELECT COUNT(*) FROM sensor_readings"
    ).fetchone()[0]
    connection.close()
    assert readings_after_correction == 4


def test_processing_failure_retries_after_monitor_restart(
    monkeypatch, tmp_path
):
    use_test_database(monkeypatch, tmp_path)
    FakeOrchestrator.calls = []
    FakeOrchestrator.fail_next = True
    dataset_path = tmp_path / "detected_hazards.csv"
    pd.DataFrame([
        sample_row(9, "2026-12-22 10:09:00").to_dict()
    ]).to_csv(dataset_path, index=False)

    monkeypatch.setattr(monitor_service, "READINGS_FILE", dataset_path)
    monkeypatch.setattr(
        monitor_service,
        "REPORTS_FILE",
        tmp_path / "agent_reports.jsonl"
    )
    monkeypatch.setattr(
        monitor_service,
        "AgentOrchestrator",
        FakeOrchestrator
    )
    monkeypatch.setattr(
        monitor_service,
        "MONITOR_INTERVAL_SECONDS",
        0
    )

    first_monitor = monitor_service.PowerGuardMonitor()
    first_monitor.start()
    assert first_monitor.next_row_index == 0

    restarted_monitor = monitor_service.PowerGuardMonitor()
    assert restarted_monitor.next_row_index == 0
    restarted_monitor.start()

    assert len(FakeOrchestrator.calls) == 2
    assert restarted_monitor.next_row_index == 1

    connection = db.get_connection()
    event_status = connection.execute(
        "SELECT status FROM monitor_events"
    ).fetchone()["status"]
    connection.close()
    assert event_status == "processed"
