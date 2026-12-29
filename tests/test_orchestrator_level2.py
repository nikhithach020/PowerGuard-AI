import json

import pandas as pd
import pytest

import agents.orchestrator as orchestrator_module
import agents.remediation_agent as remediation_module
import database.db as db
import monitoring.monitor_service as monitor_service
from agents.orchestrator import AgentOrchestrator
from agents.remediation_agent import RemediationAgent
from database import approval_service
from database.auth import hash_password
from database.monitor_store import record_sensor_reading
from monitoring.reading_identity import (
    sensor_evidence_payload,
    stable_reading_identity,
)


class FakeModels:
    def __init__(self, response_text=None, error=None):
        self.response_text = response_text
        self.error = error
        self.calls = 0

    def generate_content(self, model, contents):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return type("Response", (), {"text": self.response_text})()


class FakeClient:
    def __init__(self, response_text=None, error=None):
        self.models = FakeModels(response_text=response_text, error=error)


class StubInvestigation:
    def __init__(self, source_reading_id, status="Fire Hazard", **evidence):
        self.df = pd.DataFrame([{}])
        self.source_reading_id = source_reading_id
        self.status = status
        self.sensor_evidence = {
            "temperature": 71.0,
            "current": 18.0,
            "leakage_current": 0.8,
            "grounding_status": "normal",
            "shock_risk": False,
            "fire_risk": True,
            "early_warning": False,
        }
        self.sensor_evidence.update(evidence)
        self.calls = 0

    def refresh_data(self):
        return None

    def investigate(self, row_index, **kwargs):
        self.calls += 1
        return {
            "ai_status": "Success",
            "scenario": "orchestrator-internal-test-label",
            "status": self.status,
            "source_reading_id": self.source_reading_id,
            "sensor_evidence": dict(self.sensor_evidence),
            "evidence": [
                "Possible fire indicator reported by sensor.",
                "Recorded temperature is 71.0 C.",
            ],
        }


class StubDiagnosis:
    def __init__(self, source_reading_id):
        self.df = pd.DataFrame([{}])
        self.source_reading_id = source_reading_id
        self.calls = 0

    def refresh_data(self):
        return None

    def diagnose(self, row_index, **kwargs):
        self.calls += 1
        return {
            "ai_status": "Success",
            "source_reading_id": self.source_reading_id,
            "possible_causes": ["Possible overload; not a confirmed fault."],
            "supporting_evidence": ["Recorded temperature is 71.0 C."],
        }


class StubConfidence:
    def __init__(self, confidence_level="Moderate", decision="accept_current_assessment"):
        self.df = pd.DataFrame([{}])
        self.confidence_level = confidence_level
        self.decision = decision
        self.calls = 0

    def assess(self, investigation, diagnosis):
        self.calls += 1
        return {
            "ai_status": "Success",
            "confidence_level": self.confidence_level,
            "decision": self.decision,
            "missing_information": ["No on-site inspection."],
            "inconsistencies": [],
        }


def build_orchestrator(source_reading_id, monkeypatch, **options):
    monkeypatch.setattr(
        orchestrator_module,
        "generate_alert",
        lambda report, source_reading_id=None: {
            "success": False,
            "message": "Test alert suppressed",
        },
    )
    instance = AgentOrchestrator.__new__(AgentOrchestrator)
    instance.investigation_agent = StubInvestigation(
        source_reading_id,
        status=options.get("status", "Fire Hazard"),
        **options.get("sensor_overrides", {}),
    )
    instance.diagnosis_agent = StubDiagnosis(source_reading_id)
    instance.confidence_agent = StubConfidence(
        options.get("confidence_level", "Moderate"),
        options.get("decision", "accept_current_assessment"),
    )
    instance.remediation_agent = RemediationAgent(
        client=FakeClient(
            response_text=options.get(
                "response_text",
                json.dumps({"review_focus_fields": ["temperature"]}),
            ),
            error=options.get("gemini_error"),
        ),
        model="mock-level2-model",
    )
    return instance


@pytest.fixture
def level2_context(monkeypatch, tmp_path):
    database_path = tmp_path / "orchestrator-level2.sqlite"
    monkeypatch.setattr(db, "DB_PATH", database_path)
    db.initialize_database()

    password = "temporary-orchestrator-password"
    password_hash = hash_password(password)
    connection = db.get_connection()
    try:
        connection.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            ("Temporary Customer", "customer@level2.test", password_hash, "customer"),
        )
        customer_id = connection.execute(
            "SELECT user_id FROM users WHERE email = ?",
            ("customer@level2.test",),
        ).fetchone()["user_id"]
        connection.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            ("Temporary Officer", "officer@level2.test", password_hash, "officer"),
        )
        connection.commit()
    finally:
        connection.close()

    reading = pd.Series({
        "reading_id": 417,
        "timestamp": "2026-12-29 10:00:00",
        "current": 18.0,
        "temperature": 71.0,
        "leakage_current": 0.8,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
        "status": "Fire Hazard",
    })
    identity = stable_reading_identity(reading, "test-readings.csv")
    record_sensor_reading(
        identity,
        "test-readings.csv",
        sensor_evidence_payload(reading),
    )
    case_id = approval_service.create_case(
        identity["source_reading_id"],
        customer_id,
        "officer@level2.test",
        password,
    )
    return {
        "source_reading_id": identity["source_reading_id"],
        "case_id": case_id,
        "password": password,
        "database_path": database_path,
    }


def proposal_count():
    connection = db.get_connection()
    try:
        return connection.execute(
            "SELECT COUNT(*) FROM remediation_proposals"
        ).fetchone()[0]
    finally:
        connection.close()


def run(orchestrator, source_reading_id):
    return orchestrator.run_workflow(
        0,
        source_reading_id=source_reading_id,
    )


def test_hazardous_workflow_generates_and_persists_level2_proposal(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )

    report = run(orchestrator, level2_context["source_reading_id"])
    result = report["level2_proposal"]
    stored = approval_service.get_proposal(
        result["proposal_id"],
        "officer@level2.test",
        level2_context["password"],
    )

    assert result["status"] == "persisted"
    assert result["persistence_status"] == "persisted"
    assert result["proposal"]["case_id"] == level2_context["case_id"]
    assert result["proposal"]["source_reading_id"] == (
        level2_context["source_reading_id"]
    )
    assert result["execution_status"] == "NO_EXECUTION"
    assert stored["status"] == approval_service.PENDING_REVIEW
    assert proposal_count() == 1


def test_normal_reading_does_not_call_gemini_or_save_proposal(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"],
        monkeypatch,
        status="Normal",
        sensor_overrides={"fire_risk": False},
    )

    result = run(orchestrator, level2_context["source_reading_id"])[
        "level2_proposal"
    ]

    assert result["status"] == "not_generated"
    assert result["persistence_status"] == "not_attempted"
    assert orchestrator.remediation_agent.client.models.calls == 0
    assert proposal_count() == 0


def test_insufficient_confidence_does_not_call_gemini_or_save_proposal(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"],
        monkeypatch,
        confidence_level="Low",
        decision="escalate_for_human_review",
    )

    result = run(orchestrator, level2_context["source_reading_id"])[
        "level2_proposal"
    ]

    assert result["status"] == "not_generated"
    assert orchestrator.remediation_agent.client.models.calls == 0
    assert proposal_count() == 0


def test_missing_sensor_evidence_does_not_generate_proposal(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"],
        monkeypatch,
        sensor_overrides={"fire_risk": None},
    )

    result = run(orchestrator, level2_context["source_reading_id"])[
        "level2_proposal"
    ]

    assert result["status"] == "not_generated"
    assert result["proposal_id"] is None
    assert orchestrator.remediation_agent.client.models.calls == 0
    assert proposal_count() == 0


def test_duplicate_workflow_returns_same_proposal_without_duplicate(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )

    first = run(orchestrator, level2_context["source_reading_id"])
    repeated = run(orchestrator, level2_context["source_reading_id"])

    assert first["level2_proposal"]["proposal_id"] == (
        repeated["level2_proposal"]["proposal_id"]
    )
    assert orchestrator.remediation_agent.client.models.calls == 1
    assert proposal_count() == 1


def test_restart_reuses_saved_stages_and_proposal(level2_context, monkeypatch):
    first_orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )
    first = run(first_orchestrator, level2_context["source_reading_id"])

    restarted_orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )
    recovered = run(restarted_orchestrator, level2_context["source_reading_id"])

    assert recovered["level2_proposal"]["proposal_id"] == (
        first["level2_proposal"]["proposal_id"]
    )
    assert restarted_orchestrator.investigation_agent.calls == 0
    assert restarted_orchestrator.remediation_agent.client.models.calls == 0
    assert proposal_count() == 1


def test_gemini_failure_is_reported_without_proposal_or_persistence(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"],
        monkeypatch,
        gemini_error=ConnectionError("mock offline"),
    )

    result = run(orchestrator, level2_context["source_reading_id"])[
        "level2_proposal"
    ]

    assert result["status"] == "failed"
    assert result["persistence_status"] == "not_attempted"
    assert result["proposal"] is None
    assert proposal_count() == 0


def test_invalid_remediation_response_is_not_reported_as_generated(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"],
        monkeypatch,
        response_text="not valid JSON",
    )

    result = run(orchestrator, level2_context["source_reading_id"])[
        "level2_proposal"
    ]

    assert result["status"] == "failed"
    assert result["persistence_status"] == "not_attempted"
    assert result["proposal"] is None
    assert proposal_count() == 0


def test_risk_assessment_failure_is_not_persisted(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )

    def fail_assessment(*args, **kwargs):
        raise ValueError("simulated assessment failure")

    monkeypatch.setattr(
        remediation_module.RiskImpactAssessment,
        "assess",
        staticmethod(fail_assessment),
    )
    result = run(orchestrator, level2_context["source_reading_id"])[
        "level2_proposal"
    ]

    assert result["status"] == "failed"
    assert result["proposal"] is None
    assert proposal_count() == 0


def test_persistence_failure_is_reported_and_plan_can_retry(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )
    model_calls = orchestrator.remediation_agent.client.models

    def fail_persist(proposal):
        raise OSError("temporary database outage")

    orchestrator.remediation_agent.persist = fail_persist
    failed = run(orchestrator, level2_context["source_reading_id"])

    assert failed["level2_proposal"]["status"] == "failed"
    assert failed["level2_proposal"]["persistence_status"] == "failed"
    assert failed["level2_proposal"]["proposal"] is not None
    assert proposal_count() == 0

    recovered_orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )
    recovered = run(recovered_orchestrator, level2_context["source_reading_id"])

    assert recovered["level2_proposal"]["status"] == "persisted"
    assert recovered_orchestrator.remediation_agent.client.models.calls == 0
    assert model_calls.calls == 1
    assert proposal_count() == 1


def test_database_insert_before_stage_checkpoint_is_idempotent(
    level2_context, monkeypatch
):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )
    original_save_stage = orchestrator_module.save_workflow_stage
    failed_once = {"value": False}

    def fail_persistence_checkpoint(source_id, stage_key, result):
        if stage_key == "level2_proposal_persistence" and not failed_once["value"]:
            failed_once["value"] = True
            raise OSError("simulated checkpoint interruption")
        return original_save_stage(source_id, stage_key, result)

    monkeypatch.setattr(
        orchestrator_module,
        "save_workflow_stage",
        fail_persistence_checkpoint,
    )
    failed = run(orchestrator, level2_context["source_reading_id"])
    assert failed["level2_proposal"]["persistence_status"] == "failed"
    assert proposal_count() == 1
    connection = db.get_connection()
    try:
        inserted_proposal_id = connection.execute(
            "SELECT proposal_id FROM remediation_proposals"
        ).fetchone()["proposal_id"]
    finally:
        connection.close()

    monkeypatch.setattr(
        orchestrator_module,
        "save_workflow_stage",
        original_save_stage,
    )
    restarted = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )
    recovered = run(restarted, level2_context["source_reading_id"])

    assert recovered["level2_proposal"]["status"] == "persisted"
    assert recovered["level2_proposal"]["proposal_id"] == inserted_proposal_id
    assert restarted.remediation_agent.client.models.calls == 0
    assert proposal_count() == 1


def test_no_execution_guard_remains_enforced(level2_context, monkeypatch):
    orchestrator = build_orchestrator(
        level2_context["source_reading_id"], monkeypatch
    )
    monkeypatch.setattr(orchestrator_module, "NO_EXECUTION", False)

    with pytest.raises(RuntimeError, match="Physical execution is disabled"):
        run(orchestrator, level2_context["source_reading_id"])


def test_monitor_retries_when_level2_persistence_failed(
    monkeypatch, tmp_path
):
    database_path = tmp_path / "monitor-retry.sqlite"
    monkeypatch.setattr(db, "DB_PATH", database_path)
    row = pd.Series({
        "reading_id": 818,
        "timestamp": "2026-12-29 11:00:00",
        "current": 18.0,
        "temperature": 71.0,
        "leakage_current": 0.8,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
        "status": "Fire Hazard",
    })
    dataset_path = tmp_path / "detected_hazards.csv"
    pd.DataFrame([row]).to_csv(dataset_path, index=False)
    reports_path = tmp_path / "reports.jsonl"
    calls = []

    class RetryOrchestrator:
        def __init__(self, data_path):
            self.investigation_agent = type(
                "Agent", (), {"df": None}
            )()
            self.diagnosis_agent = type("Agent", (), {"df": None})()

        def run_workflow(self, row_index, source_reading_id=None):
            calls.append(source_reading_id)
            persistence_failed = len(calls) == 1
            return {
                "source_reading_id": source_reading_id,
                "workflow_status": "Completed",
                "level2_proposal": {
                    "persistence_status": (
                        "failed" if persistence_failed else "persisted"
                    ),
                    "reason": "temporary persistence failure",
                },
            }

    monkeypatch.setattr(monitor_service, "READINGS_FILE", dataset_path)
    monkeypatch.setattr(monitor_service, "REPORTS_FILE", reports_path)
    monkeypatch.setattr(monitor_service, "AgentOrchestrator", RetryOrchestrator)
    monkeypatch.setattr(monitor_service, "MONITOR_INTERVAL_SECONDS", 0)

    first_monitor = monitor_service.PowerGuardMonitor()
    first_monitor.start()
    assert first_monitor.next_row_index == 0

    restarted_monitor = monitor_service.PowerGuardMonitor()
    restarted_monitor.start()

    assert restarted_monitor.next_row_index == 1
    assert len(calls) == 2
