import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import agents.orchestrator as orchestrator_module
import database.approval_service as approvals
import database.db as db
import monitoring.monitor_service as monitor_service
from agents.confidence_agent import ConfidenceAgent
from agents.diagnosis_agent import DiagnosisAgent
from agents.investigation_agent import InvestigationAgent
from agents.orchestrator import AgentOrchestrator
from agents.remediation_agent import RemediationAgent
from database.auth import hash_password
from database.monitor_store import record_sensor_reading
from monitoring.reading_identity import (
    sensor_evidence_payload,
    stable_reading_identity,
)


class FakeModels:
    def __init__(self, response_text):
        self.response_text = response_text
        self.prompts = []

    def generate_content(self, model, contents):
        self.prompts.append(contents)
        return type("Response", (), {"text": self.response_text})()


class FakeClient:
    def __init__(self, response_text):
        self.models = FakeModels(response_text)


def _build_orchestrator(data_path, confidence_response):
    investigation = InvestigationAgent.__new__(InvestigationAgent)
    investigation.data_path = str(data_path)
    investigation.df = pd.read_csv(data_path)
    investigation.client = FakeClient(
        "The simulated sensor reports a possible hazard; "
        "qualified review is required."
    )
    investigation.model = "mock-investigation"

    diagnosis = DiagnosisAgent.__new__(DiagnosisAgent)
    diagnosis.data_path = str(data_path)
    diagnosis.df = pd.read_csv(data_path)
    diagnosis.client = FakeClient(
        "Possible overload may explain the reported readings. "
        "This is a hypothesis, not a confirmed fault."
    )
    diagnosis.model = "mock-diagnosis"

    confidence = ConfidenceAgent.__new__(ConfidenceAgent)
    confidence.client = FakeClient(confidence_response)
    confidence.model = "mock-confidence"
    confidence.allowed_confidence_levels = [
        "High",
        "Moderate",
        "Low",
        "Insufficient Evidence",
    ]
    confidence.allowed_decisions = [
        "accept_current_assessment",
        "request_more_investigation",
        "request_diagnosis_review",
        "escalate_for_human_review",
    ]

    orchestrator = AgentOrchestrator.__new__(AgentOrchestrator)
    orchestrator.data_path = str(data_path)
    orchestrator.investigation_agent = investigation
    orchestrator.diagnosis_agent = diagnosis
    orchestrator.confidence_agent = confidence
    orchestrator.remediation_agent = RemediationAgent(
        client=FakeClient(
            json.dumps({"review_focus_fields": ["temperature", "fire_risk"]})
        ),
        model="mock-remediation",
    )
    return orchestrator


@pytest.mark.parametrize(
    ("status", "early_warning", "expected_risk"),
    [
        ("Developing Electrical Risk", True, "Moderate"),
        ("Fire Hazard", False, "High"),
    ],
)
def test_hazard_detection_to_officer_decision_end_to_end(
    monkeypatch,
    tmp_path,
    status,
    early_warning,
    expected_risk,
):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "end-to-end.sqlite")
    db.initialize_database()

    password = "temporary-e2e-dashboard-password"
    password_hash = hash_password(password)
    connection = db.get_connection()
    try:
        connection.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            ("E2E Customer", "e2e-customer@example.test", password_hash, "customer"),
        )
        customer_id = connection.execute(
            "SELECT user_id FROM users WHERE email = ?",
            ("e2e-customer@example.test",),
        ).fetchone()["user_id"]
        connection.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            ("E2E Officer", "e2e-officer@example.test", password_hash, "officer"),
        )
        officer_id = connection.execute(
            "SELECT user_id FROM users WHERE email = ?",
            ("e2e-officer@example.test",),
        ).fetchone()["user_id"]
        connection.commit()
    finally:
        connection.close()

    readings_path = tmp_path / "detected_hazards.csv"
    reports_path = tmp_path / "agent_reports.jsonl"
    row = pd.Series({
        "reading_id": 928,
        "timestamp": "2026-12-29 12:00:00",
        "scenario": "e2e-simulator-label-must-not-reach-gemini",
        "status": status,
        "warning_type": status,
        "voltage": 230.0,
        "current": 18.0,
        "temperature": 71.0,
        "leakage_current": 0.8,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": status == "Fire Hazard",
        "early_warning": early_warning,
    })
    pd.DataFrame([row]).to_csv(readings_path, index=False)
    identity = stable_reading_identity(row, readings_path.name)
    record_sensor_reading(
        identity,
        readings_path.name,
        sensor_evidence_payload(row),
    )
    case_id = approvals.create_case(
        identity["source_reading_id"],
        customer_id,
        "e2e-officer@example.test",
        password,
    )

    confidence_response = json.dumps({
        "confidence_level": "Moderate",
        "decision": "accept_current_assessment",
        "evidence_quality": "The reported flags and sensor values agree.",
        "missing_information": ["No on-site inspection."],
        "inconsistencies": [],
        "reasoning": "Evidence supports a cautious professional review.",
    })
    orchestrator = _build_orchestrator(
        readings_path,
        confidence_response,
    )
    monkeypatch.setattr(
        orchestrator_module,
        "generate_alert",
        lambda report, source_reading_id=None: {
            "success": False,
            "message": "No alert needed for the integration test.",
        },
    )
    monkeypatch.setattr(
        monitor_service,
        "READINGS_FILE",
        readings_path,
    )
    monkeypatch.setattr(
        monitor_service,
        "REPORTS_FILE",
        reports_path,
    )
    monkeypatch.setattr(
        monitor_service,
        "AgentOrchestrator",
        lambda data_path: orchestrator,
    )

    monitor = monitor_service.PowerGuardMonitor()
    assert monitor.process_reading(0) == "processed"

    report_record = json.loads(reports_path.read_text(encoding="utf-8").splitlines()[0])
    report = report_record["report"]
    proposal_result = report["level2_proposal"]
    proposal_id = proposal_result["proposal_id"]
    stored = approvals.get_proposal(
        proposal_id,
        "e2e-officer@example.test",
        password,
    )
    assert report["workflow_status"] == "Completed"
    assert proposal_result["persistence_status"] == "persisted"
    assert stored["case_id"] == case_id
    assert stored["source_reading_id"] == identity["source_reading_id"]
    assert stored["remediation_proposal"]["risk_level"] == expected_risk
    assert stored["status"] == approvals.PENDING_REVIEW
    assert stored["remediation_proposal"]["execution_status"] == "NO_EXECUTION"
    assert "Readings are simulated" in " ".join(
        stored["risk_assessment"]["evidence_limitations"]
    )

    prompts = (
        orchestrator.investigation_agent.client.models.prompts
        + orchestrator.diagnosis_agent.client.models.prompts
        + orchestrator.confidence_agent.client.models.prompts
        + orchestrator.remediation_agent.client.models.prompts
    )
    assert prompts
    assert all(
        "e2e-simulator-label-must-not-reach-gemini" not in prompt
        for prompt in prompts
    )

    dashboard_script = """
import streamlit as st
from dashboard.level2_center import render_level2_center

render_level2_center(
    st.session_state["current_user"],
    st.session_state["reports"],
)
"""
    officer = {
        "user_id": officer_id,
        "full_name": "E2E Officer",
        "email": "e2e-officer@example.test",
        "role": "officer",
    }
    app = AppTest.from_string(dashboard_script, default_timeout=10)
    app.session_state["current_user"] = officer
    app.session_state["reports"] = [report_record]
    app.run()

    rendered = "\n".join(
        [item.value for item in app.get("markdown")]
        + [item.value for item in app.get("text")]
        + [item.value for item in app.get("info")]
        + [item.value for item in app.get("success")]
        + [item.value for item in app.get("warning")]
    )
    assert not app.exception
    assert "Pending human review" in rendered
    assert "Possible root-cause hypotheses" in rendered
    assert "NO_EXECUTION" in rendered
    assert "Readings are simulated and have not been independently verified" in rendered

    decision_prefix = f"level2_decision_{proposal_id}"
    app.text_input(key=f"{decision_prefix}_password").set_value(password)
    app.checkbox(key=f"{decision_prefix}_confirm").check()
    app.form_submit_button(key=f"{decision_prefix}_submit").click().run()

    assert not app.exception
    assert approvals.get_proposal(
        proposal_id,
        "e2e-officer@example.test",
        password,
    )["status"] == approvals.APPROVED_FOR_PROFESSIONAL_REVIEW
    decision_history = approvals.list_decision_history_for_user(
        case_id,
        officer_id,
    )
    audit_history = approvals.list_audit_history_for_user(case_id, officer_id)
    assert len(decision_history) == len(audit_history) == 1
    assert decision_history[0]["officer_name"] == "E2E Officer"
    assert audit_history[0]["actor_name"] == "E2E Officer"

    app.run()
    assert any(
        "Approved for professional review" in item.value
        for item in app.get("info")
    )

    customer = {
        "user_id": customer_id,
        "full_name": "E2E Customer",
        "email": "e2e-customer@example.test",
        "role": "customer",
    }
    customer_app = AppTest.from_string(dashboard_script, default_timeout=10)
    customer_app.session_state["current_user"] = customer
    customer_app.session_state["reports"] = [report_record]
    customer_app.run()
    assert not customer_app.exception
    assert not customer_app.form_submit_button
