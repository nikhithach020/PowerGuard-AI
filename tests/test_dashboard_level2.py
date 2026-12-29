import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import database.approval_service as approvals
import database.db as db
from database.auth import hash_password
from database.monitor_store import record_sensor_reading
from monitoring.reading_identity import (
    sensor_evidence_payload,
    stable_reading_identity,
)


APP_TEST_SCRIPT = """
import streamlit as st
from dashboard.level2_center import render_level2_center

render_level2_center(
    st.session_state["current_user"],
    st.session_state.get("reports", []),
)
"""

TEST_PASSWORD = "temporary-dashboard-password"
OFFICER_EMAIL = "officer@dashboard.test"
CUSTOMER_EMAIL = "customer@dashboard.test"
OTHER_CUSTOMER_EMAIL = "other@dashboard.test"


@pytest.fixture
def dashboard_context(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "dashboard.sqlite")
    db.initialize_database()

    password_hash = hash_password(TEST_PASSWORD)
    connection = db.get_connection()
    try:
        users = (
            ("Dashboard Officer", OFFICER_EMAIL, "officer"),
            ("Dashboard Customer", CUSTOMER_EMAIL, "customer"),
            ("Other Customer", OTHER_CUSTOMER_EMAIL, "customer"),
        )
        for full_name, email, role in users:
            connection.execute(
                """
                INSERT INTO users (full_name, email, password_hash, role)
                VALUES (?, ?, ?, ?)
                """,
                (full_name, email, password_hash, role),
            )
        user_ids = {
            email: connection.execute(
                "SELECT user_id FROM users WHERE email = ?",
                (email,),
            ).fetchone()["user_id"]
            for _, email, _ in users
        }
        connection.commit()
    finally:
        connection.close()

    row = pd.Series({
        "reading_id": 271,
        "timestamp": "2026-12-29 12:00:00",
        "voltage": 230.0,
        "current": 18.0,
        "temperature": 71.0,
        "leakage_current": 0.8,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
        "status": "Fire Hazard",
    })
    identity = stable_reading_identity(row, "dashboard-test.csv")
    record_sensor_reading(
        identity,
        "dashboard-test.csv",
        sensor_evidence_payload(row),
    )
    case_id = approvals.create_case(
        identity["source_reading_id"],
        user_ids[CUSTOMER_EMAIL],
        OFFICER_EMAIL,
        TEST_PASSWORD,
    )
    proposal = {
        "case_id": case_id,
        "source_reading_id": identity["source_reading_id"],
        "hazard_type": "Fire Hazard",
        "possible_root_cause": ["Possible overload; not a confirmed fault."],
        "sensor_evidence": sensor_evidence_payload(row),
        "supporting_evidence": [
            "Possible fire indicator reported by sensor.",
            "Recorded temperature is 71.0 C.",
        ],
        "review_focus_fields": ["temperature", "fire_risk"],
        "recommended_remediation": (
            "A qualified electrician should review the reported fire hazard."
        ),
        "recommendation_reasoning": (
            "Based on recorded indicators; causes remain hypotheses."
        ),
        "risk_level": "High",
        "risk_assessment": {
            "risk_level": "High",
            "diagnosis_confidence": "Moderate",
            "potential_consequences": ["Potential overheating or fire exposure"],
            "expected_impact": "Professional review may clarify the indicators.",
            "risk_if_unresolved": "Reported indicators remain unassessed.",
            "evidence_limitations": ["Simulated readings."],
        },
        "expected_impact": "Professional review may clarify the indicators.",
        "validation_approach": "A qualified electrician sets the approach.",
        "rollback_considerations": "No changes are applied by the software.",
        "uncertainty": ["Possible causes are unconfirmed hypotheses."],
        "professional_review_requirement": (
            "Qualified electrician review is required."
        ),
        "professional_review_required": True,
        "execution_status": "NO_EXECUTION",
    }
    proposal_id = approvals.save_level2_proposal(proposal)
    report = {
        "source_reading_id": identity["source_reading_id"],
        "workflow_status": "Completed",
        "investigation": {
            "source_reading_id": identity["source_reading_id"],
            "conclusion": "The sensor reported a possible fire indicator.",
            "evidence": ["Recorded temperature is 71.0 C."],
        },
        "diagnosis": {
            "possible_causes": proposal["possible_root_cause"],
            "supporting_evidence": proposal["supporting_evidence"],
        },
        "confidence": {"confidence_level": "Moderate"},
    }

    return {
        "officer": {
            "user_id": user_ids[OFFICER_EMAIL],
            "full_name": "Dashboard Officer",
            "email": OFFICER_EMAIL,
            "role": "officer",
        },
        "customer": {
            "user_id": user_ids[CUSTOMER_EMAIL],
            "full_name": "Dashboard Customer",
            "email": CUSTOMER_EMAIL,
            "role": "customer",
        },
        "other_customer": {
            "user_id": user_ids[OTHER_CUSTOMER_EMAIL],
            "full_name": "Other Customer",
            "email": OTHER_CUSTOMER_EMAIL,
            "role": "customer",
        },
        "customer_id": user_ids[CUSTOMER_EMAIL],
        "other_customer_id": user_ids[OTHER_CUSTOMER_EMAIL],
        "source_reading_id": identity["source_reading_id"],
        "case_id": case_id,
        "proposal_id": proposal_id,
        "proposal": proposal,
        "report": report,
    }


def make_app(user, reports=None, state=None):
    app = AppTest.from_string(APP_TEST_SCRIPT, default_timeout=10)
    app.session_state["current_user"] = user
    app.session_state["reports"] = reports or []
    for key, value in (state or {}).items():
        app.session_state[key] = value
    return app.run()


def proposal_count():
    connection = db.get_connection()
    try:
        return connection.execute(
            "SELECT COUNT(*) FROM remediation_proposals"
        ).fetchone()[0]
    finally:
        connection.close()


def add_reading(reading_id):
    row = pd.Series({
        "reading_id": reading_id,
        "timestamp": f"2026-12-29 12:{reading_id % 60:02d}:00",
        "voltage": 230.0,
        "current": 17.0,
        "temperature": 69.0,
        "leakage_current": 0.7,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
        "status": "Fire Hazard",
    })
    identity = stable_reading_identity(row, "dashboard-test.csv")
    record_sensor_reading(
        identity,
        "dashboard-test.csv",
        sensor_evidence_payload(row),
    )
    return identity


def add_case(context, reading_id):
    identity = add_reading(reading_id)
    case_id = approvals.create_case(
        identity["source_reading_id"],
        context["customer_id"],
        OFFICER_EMAIL,
        TEST_PASSWORD,
    )
    return identity, case_id


def test_level2_section_loads_and_displays_complete_proposal(dashboard_context):
    context = dashboard_context
    app = make_app(context["officer"], [{
        "generated_at": "2026-12-29T12:05:00",
        "report": context["report"],
    }])

    assert not app.exception
    rendered = "\n".join(
        [element.value for element in app.get("markdown")]
        + [element.value for element in app.get("subheader")]
        + [element.value for element in app.get("text")]
        + [element.value for element in app.get("caption")]
        + [element.value for element in app.get("info")]
        + [element.value for element in app.get("warning")]
        + [element.value for element in app.get("success")]
    )
    assert "Level 2 Remediation & Approval Center" in rendered
    assert "Proposal generated" in rendered
    assert "NO_EXECUTION" in rendered
    assert "Case ID" in rendered
    assert context["case_id"] in rendered
    assert context["source_reading_id"] in rendered
    assert "Possible root-cause hypotheses" in rendered
    assert "not confirmed physical faults" in rendered
    assert "Recommendation reasoning" in rendered
    assert "Risk if unresolved" in rendered
    assert "Rollback considerations" in rendered


def test_missing_proposal_data_and_malformed_reports_do_not_crash(
    dashboard_context,
):
    context = dashboard_context
    identity, legacy_case_id = add_case(context, 299)
    legacy_id = approvals.save_remediation_proposal(
        legacy_case_id,
        identity["source_reading_id"],
        {"legacy_field": "partial record"},
        {"risk_level": "High"},
    )
    malformed_reports = [
        None,
        {"report": "not an object"},
        {"report": {
            "source_reading_id": identity["source_reading_id"],
            "level2_proposal": "malformed",
        }},
    ]

    proposal_label = (
        f"{approvals.PENDING_REVIEW} · version 1 · "
        f"{identity['source_reading_id'][:16]}"
    )
    app = make_app(
        context["officer"],
        malformed_reports,
        {
            f"level2_proposal_select_{context['officer']['user_id']}":
                proposal_label,
        },
    )

    assert not app.exception
    assert legacy_id
    assert any("not present" in str(item.value) for item in app.get("text"))


def test_customer_sees_only_owned_proposals_and_no_decision_controls(
    dashboard_context,
):
    context = dashboard_context
    owner_app = make_app(context["customer"])
    assert not owner_app.exception
    assert any("Proposal generated" in item.value for item in owner_app.success)
    assert not owner_app.form_submit_button

    app = make_app(context["other_customer"])

    assert not app.exception
    assert any("No proposals are available" in item.value for item in app.info)
    assert not app.form_submit_button
    with pytest.raises(PermissionError):
        approvals.record_decision(
            context["proposal_id"],
            OTHER_CUSTOMER_EMAIL,
            TEST_PASSWORD,
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )


@pytest.mark.parametrize(
    ("decision_label", "reason", "expected_status"),
    [
        (
            "Approve for professional review",
            "",
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        ),
        ("Reject proposal", "Evidence needs additional review.", approvals.REJECTED),
        ("Request revision", "Add missing sensor context.", approvals.REQUIRES_REVISION),
    ],
)
def test_authorized_officer_can_decide_and_history_is_displayed(
    dashboard_context,
    decision_label,
    reason,
    expected_status,
):
    context = dashboard_context
    app = make_app(context["officer"])
    decision_key = f"level2_decision_{context['proposal_id']}_decision"
    reason_key = f"level2_decision_{context['proposal_id']}_reason"
    password_key = f"level2_decision_{context['proposal_id']}_password"
    confirm_key = f"level2_decision_{context['proposal_id']}_confirm"
    submit_key = f"level2_decision_{context['proposal_id']}_submit"

    app.selectbox(key=decision_key).select(decision_label)
    if reason:
        app.text_area(key=reason_key).set_value(reason)
    app.text_input(key=password_key).set_value(TEST_PASSWORD)
    app.checkbox(key=confirm_key).check()
    app.form_submit_button(key=submit_key).click().run()

    assert not app.exception
    assert approvals.get_proposal(
        context["proposal_id"],
        OFFICER_EMAIL,
        TEST_PASSWORD,
    )["status"] == expected_status

    history = approvals.list_decision_history_for_user(
        context["case_id"],
        context["officer"]["user_id"],
    )
    audit = approvals.list_audit_history_for_user(
        context["case_id"],
        context["officer"]["user_id"],
    )
    assert len(history) == len(audit) == 1
    assert history[0]["officer_name"] == "Dashboard Officer"
    assert history[0]["decided_at"]
    assert audit[0]["actor_name"] == "Dashboard Officer"
    assert any("Dashboard Officer" in item.value for item in app.get("success"))
    history_text = [item.value for item in app.get("text")]
    history_text.extend(item.value for item in app.get("markdown"))
    assert any(
        "Dashboard Officer" in item for item in history_text
    )


def test_unassigned_hazard_is_shown_and_assigned_only_by_officer(
    dashboard_context,
    monkeypatch,
):
    context = dashboard_context
    row = pd.Series({
        "reading_id": 272,
        "timestamp": "2026-12-29 12:01:00",
        "voltage": 230.0,
        "current": 17.0,
        "temperature": 69.0,
        "leakage_current": 0.7,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
        "status": "Fire Hazard",
    })
    identity = stable_reading_identity(row, "dashboard-test.csv")
    record_sensor_reading(
        identity,
        "dashboard-test.csv",
        sensor_evidence_payload(row),
    )
    app = make_app(context["officer"])
    assert not app.exception
    assert any(
        "Hazardous readings requiring case assignment" in item.value
        for item in app.get("markdown")
    )
    assert any(
        "does not replay a reading" in item.value
        for item in app.get("caption")
    )

    prefix = f"level2_case_assignment_{context['officer']['user_id']}"
    app.selectbox(key=f"{prefix}_reading").select(
        next(
            label
            for label in app.selectbox(key=f"{prefix}_reading").options
            if identity["source_reading_id"][:12] in label
        )
    )
    app.selectbox(key=f"{prefix}_customer").select(
        "Dashboard Customer · customer@dashboard.test"
    )
    app.text_input(key=f"{prefix}_password").set_value(TEST_PASSWORD)
    app.checkbox(key=f"{prefix}_confirm").check()
    app.form_submit_button(key=f"{prefix}_submit").click().run()

    assert not app.exception
    assert approvals.find_case_id_for_source_reading(
        identity["source_reading_id"]
    ), [str(item.value) for item in app.error]
    assert any(
        "No unassigned hazardous readings" in item.value
        for item in app.info
    )


def test_dashboard_refresh_does_not_create_duplicate_proposals(
    dashboard_context,
):
    context = dashboard_context
    app = make_app(context["officer"])
    initial_count = proposal_count()

    app.run()
    app.run()

    assert not app.exception
    assert proposal_count() == initial_count == 1
    assert any("NO_EXECUTION" in item.value for item in app.warning)


def test_unassigned_and_failure_report_statuses_are_visible(dashboard_context):
    context = dashboard_context
    first_unassigned = add_reading(303)
    second_unassigned = add_reading(304)
    first_source = first_unassigned["source_reading_id"]
    second_source = second_unassigned["source_reading_id"]
    reports = [
        {
            "generated_at": "2026-12-29T12:06:00",
            "report": {
                "source_reading_id": first_source,
                "level2_proposal": {
                    "status": "not_generated",
                    "reason": "No officer-assigned approval case exists.",
                },
            },
        },
        {
            "generated_at": "2026-12-29T12:07:00",
            "report": {
                "source_reading_id": second_source,
                "level2_proposal": {
                    "status": "failed",
                    "reason": "Remediation response could not be validated.",
                },
            },
        },
    ]
    app = make_app(context["officer"], reports)

    assert not app.exception
    messages = [str(item.value) for item in app.warning]
    assert any("Proposal generation failed" in item for item in messages)
    assert any("Case assignment required" in item for item in messages)
