import json

import pandas as pd
import pytest

import agents.remediation_agent as remediation_module
import database.approval_service as approvals
import database.db as db
from database.auth import hash_password
from agents.remediation_agent import RemediationAgent
from database.monitor_store import record_sensor_reading
from monitoring.reading_identity import (
    sensor_evidence_payload,
    stable_reading_identity,
)


class FakeModels:
    def __init__(self, response_text=None, error=None):
        self.response_text = response_text
        self.error = error
        self.prompt = None

    def generate_content(self, model, contents):
        self.prompt = contents
        if self.error is not None:
            raise self.error
        return type("Response", (), {"text": self.response_text})()


class FakeClient:
    def __init__(self, response_text=None, error=None):
        self.models = FakeModels(response_text=response_text, error=error)


def reports():
    investigation = {
        "ai_status": "Success",
        "status": "Fire Hazard",
        "source_reading_id": "reading-1",
        "sensor_evidence": {
            "temperature": 71.0,
            "current": 18.0,
            "shock_risk": False,
            "fire_risk": True,
            "early_warning": False,
            "scenario_label": "internal-simulator-case",
        },
        "evidence": [
            "Sensor detection indicates a possible fire risk.",
            "High temperature detected: 71.0 °C",
        ],
        "scenario": "internal-simulator-case",
    }
    diagnosis = {
        "ai_status": "Success",
        "source_reading_id": "reading-1",
        "possible_causes": ["Possible overload; not a confirmed fault."],
        "supporting_evidence": ["Recorded temperature is 71.0 °C."],
        "scenario_id": "internal-simulator-case",
    }
    confidence = {
        "ai_status": "Success",
        "confidence_level": "Moderate",
        "decision": "accept_current_assessment",
        "missing_information": ["No on-site inspection."],
        "inconsistencies": [],
    }
    return investigation, diagnosis, confidence


def agent_for(response_text=None, error=None):
    return RemediationAgent(
        client=FakeClient(response_text=response_text, error=error),
        model="mock-model",
    )


def test_valid_response_builds_evidence_bounded_no_execution_proposal():
    investigation, diagnosis, confidence = reports()
    agent = agent_for(
        json.dumps({"review_focus_fields": ["temperature", "fire_risk"]})
    )

    result = agent.plan(
        "case-1",
        "reading-1",
        investigation,
        diagnosis,
        confidence,
    )

    assert result["status"] == "ready_for_review"
    proposal = result["proposal"]
    assert proposal["case_id"] == "case-1"
    assert proposal["source_reading_id"] == "reading-1"
    assert proposal["sensor_evidence"]["temperature"] == 71.0
    assert proposal["possible_root_cause"] == diagnosis["possible_causes"]
    assert proposal["risk_assessment"]["risk_level"] == "High"
    assert proposal["execution_status"] == "NO_EXECUTION"
    assert proposal["professional_review_required"] is True
    assert "internal-simulator-case" not in agent.client.models.prompt
    assert "71.0" in agent.client.models.prompt


def test_invalid_gemini_json_does_not_create_proposal():
    investigation, diagnosis, confidence = reports()
    result = agent_for("not json").plan(
        "case-1", "reading-1", investigation, diagnosis, confidence
    )

    assert result["status"] == "failed"
    assert result["proposal"] is None


def test_missing_sensor_evidence_is_rejected_before_gemini_call():
    investigation, diagnosis, confidence = reports()
    del investigation["sensor_evidence"]["fire_risk"]
    agent = agent_for(json.dumps({"review_focus_fields": ["temperature"]}))

    result = agent.plan(
        "case-1", "reading-1", investigation, diagnosis, confidence
    )

    assert result["status"] == "not_generated"
    assert "fire_risk" in result["reason"]
    assert agent.client.models.prompt is None


def test_invalid_numeric_sensor_evidence_is_rejected():
    investigation, diagnosis, confidence = reports()
    investigation["sensor_evidence"]["temperature"] = "not-a-number"
    agent = agent_for(json.dumps({"review_focus_fields": ["temperature"]}))

    result = agent.plan(
        "case-1", "reading-1", investigation, diagnosis, confidence
    )

    assert result["status"] == "not_generated"
    assert "temperature is invalid" in result["reason"]
    assert agent.client.models.prompt is None


def test_normal_reading_does_not_generate_proposal():
    investigation, diagnosis, confidence = reports()
    investigation["status"] = "Normal"
    investigation["sensor_evidence"]["fire_risk"] = False
    agent = agent_for(json.dumps({"review_focus_fields": ["temperature"]}))

    result = agent.plan(
        "case-1", "reading-1", investigation, diagnosis, confidence
    )

    assert result["status"] == "not_generated"
    assert result["proposal"] is None
    assert agent.client.models.prompt is None


def test_uncertain_diagnosis_is_escalated_without_proposal():
    investigation, diagnosis, confidence = reports()
    confidence["confidence_level"] = "Low"
    confidence["decision"] = "escalate_for_human_review"
    agent = agent_for(json.dumps({"review_focus_fields": ["temperature"]}))

    result = agent.plan(
        "case-1", "reading-1", investigation, diagnosis, confidence
    )

    assert result["status"] == "not_generated"
    assert result["proposal"] is None
    assert agent.client.models.prompt is None


def test_gemini_api_failure_is_reported_without_proposal():
    investigation, diagnosis, confidence = reports()
    result = agent_for(error=ConnectionError("mock offline")).plan(
        "case-1", "reading-1", investigation, diagnosis, confidence
    )

    assert result["status"] == "failed"
    assert result["proposal"] is None


def test_unsupported_gemini_evidence_field_is_rejected():
    investigation, diagnosis, confidence = reports()
    result = agent_for(
        json.dumps({"review_focus_fields": ["invented_sensor"]})
    ).plan("case-1", "reading-1", investigation, diagnosis, confidence)

    assert result["status"] == "failed"
    assert result["proposal"] is None


def test_no_execution_is_enforced_by_agent_and_persistence(monkeypatch):
    investigation, diagnosis, confidence = reports()
    agent = agent_for(
        json.dumps({"review_focus_fields": ["temperature"]})
    )
    monkeypatch.setattr(remediation_module, "NO_EXECUTION", False)

    with pytest.raises(RuntimeError, match="review-only"):
        agent.plan(
            "case-1", "reading-1", investigation, diagnosis, confidence
        )

    monkeypatch.setattr(remediation_module, "NO_EXECUTION", True)
    with pytest.raises(ValueError, match="execution_status"):
        approvals.save_level2_proposal({
            "execution_status": "EXECUTE",
        })


def test_valid_proposal_uses_existing_approval_service(monkeypatch):
    investigation, diagnosis, confidence = reports()
    result = agent_for(
        json.dumps({"review_focus_fields": ["temperature"]})
    ).plan("case-1", "reading-1", investigation, diagnosis, confidence)
    saved = {}

    def fake_save(case_id, source_reading_id, proposal, risk_assessment):
        saved.update({
            "case_id": case_id,
            "source_reading_id": source_reading_id,
            "proposal": proposal,
            "risk_assessment": risk_assessment,
        })
        return "proposal-1"

    monkeypatch.setattr(approvals, "save_remediation_proposal", fake_save)
    monkeypatch.setattr(approvals, "_find_level2_proposal", lambda *args: None)
    proposal_id = approvals.save_level2_proposal(result["proposal"])

    assert proposal_id == "proposal-1"
    assert saved["case_id"] == "case-1"
    assert saved["source_reading_id"] == "reading-1"
    assert saved["proposal"]["execution_status"] == "NO_EXECUTION"
    assert saved["risk_assessment"]["risk_level"] == "High"


def test_plan_and_persist_uses_existing_service_with_temporary_database(
    monkeypatch,
    tmp_path,
):
    database_path = tmp_path / "remediation.sqlite"
    monkeypatch.setattr(db, "DB_PATH", database_path)
    db.initialize_database()

    password = "temporary-test-password"
    connection = db.get_connection()
    try:
        password_hash = hash_password(password)
        connection.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            ("Test Customer", "customer@test.invalid", password_hash, "customer"),
        )
        customer_id = connection.execute(
            "SELECT user_id FROM users WHERE email = ?",
            ("customer@test.invalid",),
        ).fetchone()["user_id"]
        connection.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            ("Test Officer", "officer@test.invalid", password_hash, "officer"),
        )
        connection.commit()
    finally:
        connection.close()

    row = pd.Series({
        "reading_id": 41,
        "timestamp": "2026-03-01 10:00:00",
        "current": 18.0,
        "temperature": 71.0,
        "leakage_current": 0.8,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
        "status": "Fire Hazard",
    })
    identity = stable_reading_identity(row, "test-readings.csv")
    record_sensor_reading(
        identity,
        "test-readings.csv",
        sensor_evidence_payload(row),
    )
    case_id = approvals.create_case(
        identity["source_reading_id"],
        customer_id,
        "officer@test.invalid",
        password,
    )
    investigation, diagnosis, confidence = reports()
    investigation["source_reading_id"] = identity["source_reading_id"]
    diagnosis["source_reading_id"] = identity["source_reading_id"]
    result = agent_for(
        json.dumps({"review_focus_fields": ["temperature"]})
    ).plan_and_persist(
        case_id,
        identity["source_reading_id"],
        investigation,
        diagnosis,
        confidence,
    )

    stored = approvals.get_proposal(
        result["proposal_id"],
        "officer@test.invalid",
        password,
    )
    assert result["status"] == "ready_for_review"
    assert stored["case_id"] == case_id
    assert stored["source_reading_id"] == identity["source_reading_id"]
    assert stored["status"] == approvals.PENDING_REVIEW
    assert stored["remediation_proposal"]["execution_status"] == "NO_EXECUTION"
