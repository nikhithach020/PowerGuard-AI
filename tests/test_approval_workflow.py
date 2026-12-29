import sqlite3

import pandas as pd
import pytest

import database.approval_service as approvals
import database.db as db
from database.auth import hash_password
from database.monitor_store import record_sensor_reading
from monitoring.reading_identity import (
    sensor_evidence_payload,
    stable_reading_identity,
)


CUSTOMER_EMAIL = "customer@example.test"
TEST_PASSWORD = "approval-test-password"
CUSTOMER_PASSWORD = TEST_PASSWORD
OTHER_CUSTOMER_EMAIL = "other-customer@example.test"
OTHER_CUSTOMER_PASSWORD = TEST_PASSWORD
OFFICER_EMAIL = "officer@example.test"
OFFICER_PASSWORD = TEST_PASSWORD
ADMIN_EMAIL = "admin@example.test"
ADMIN_PASSWORD = TEST_PASSWORD


@pytest.fixture
def approval_context(monkeypatch, tmp_path):
    database_path = tmp_path / "approval.sqlite"
    monkeypatch.setattr(db, "DB_PATH", database_path)
    db.initialize_database()

    password_hash = hash_password(TEST_PASSWORD)
    connection = db.get_connection()
    try:
        users = (
            ("Customer", CUSTOMER_EMAIL, "customer"),
            (
                "Other Customer",
                OTHER_CUSTOMER_EMAIL,
                "customer",
            ),
            ("Authorized Officer", OFFICER_EMAIL, "officer"),
            ("Authorized Admin", ADMIN_EMAIL, "admin"),
        )
        for full_name, email, role in users:
            connection.execute(
                """
                INSERT INTO users (full_name, email, password_hash, role)
                VALUES (?, ?, ?, ?)
                """,
                (full_name, email, password_hash, role),
            )
        customer_id = connection.execute(
            "SELECT user_id FROM users WHERE email = ?",
            (CUSTOMER_EMAIL,),
        ).fetchone()["user_id"]
        connection.commit()
    finally:
        connection.close()

    row = pd.Series({
        "reading_id": 735,
        "timestamp": "2026-12-29 09:00:00",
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
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )
    proposal_id = approvals.save_remediation_proposal(
        case_id,
        identity["source_reading_id"],
        {
            "recommendation": (
                "Arrange inspection by a qualified electrician."
            ),
            "execution": "not_authorized",
        },
        {
            "level": "moderate",
            "limitations": ["Simulated sensor evidence"],
        },
    )
    return {
        "database_path": database_path,
        "case_id": case_id,
        "customer_id": customer_id,
        "proposal_id": proposal_id,
        "source_reading_id": identity["source_reading_id"],
    }


def proposal_status(proposal_id):
    connection = db.get_connection()
    try:
        row = connection.execute(
            "SELECT status FROM remediation_proposals WHERE proposal_id = ?",
            (proposal_id,),
        ).fetchone()
        return row["status"] if row else None
    finally:
        connection.close()


def test_authorized_officer_approval_and_dashboard_integration_contract(
    approval_context,
):
    context = approval_context

    pending = approvals.list_pending_proposals(
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )
    assert [item["proposal_id"] for item in pending] == [
        context["proposal_id"]
    ]

    complete = approvals.get_proposal(
        context["proposal_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )
    assert complete["remediation_proposal"]["execution"] == "not_authorized"
    assert complete["risk_assessment"]["level"] == "moderate"
    assert complete["source_reading_id"] == context["source_reading_id"]

    decision = approvals.record_decision(
        context["proposal_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
        approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
    )
    assert decision["officer_role"] == "officer"
    assert decision["decision"] == approvals.APPROVED_FOR_PROFESSIONAL_REVIEW
    assert decision["decided_at"]
    assert proposal_status(context["proposal_id"]) == (
        approvals.APPROVED_FOR_PROFESSIONAL_REVIEW
    )

    history = approvals.list_decision_history(
        context["case_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )
    audit = approvals.list_audit_history(
        context["case_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )
    assert len(history) == len(audit) == 1
    assert history[0]["officer_user_id"] == decision["officer_user_id"]
    assert audit[0]["actor_role"] == "officer"
    assert audit[0]["source_reading_id"] == context["source_reading_id"]


def test_authorized_officer_rejection_persists_reason(approval_context):
    context = approval_context
    decision = approvals.record_decision(
        context["proposal_id"],
        ADMIN_EMAIL,
        ADMIN_PASSWORD,
        approvals.REJECTED,
        "Evidence is insufficient for professional review.",
    )

    assert decision["decision"] == approvals.REJECTED
    assert decision["reason"] == (
        "Evidence is insufficient for professional review."
    )
    assert decision["officer_role"] == "admin"
    assert proposal_status(context["proposal_id"]) == approvals.REJECTED


def test_revision_request_creates_a_new_immutable_proposal_version(
    approval_context,
):
    context = approval_context
    original = approvals.get_proposal(
        context["proposal_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )
    approvals.record_decision(
        context["proposal_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
        approvals.REQUIRES_REVISION,
        "Include a qualified electrician inspection scope.",
    )

    revised_id = approvals.save_remediation_proposal(
        context["case_id"],
        context["source_reading_id"],
        {
            "recommendation": "Arrange a qualified electrician inspection.",
            "scope": "Inspect the identified circuit and report findings.",
        },
        {
            "level": "moderate",
            "limitations": ["Simulated sensor evidence"],
        },
    )
    revised = approvals.get_proposal(
        revised_id,
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )

    assert revised_id != context["proposal_id"]
    assert revised["proposal_version"] == 2
    assert revised["status"] == approvals.PENDING_REVIEW
    assert approvals.get_proposal(
        context["proposal_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )["remediation_proposal"] == original["remediation_proposal"]
    connection = db.get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            connection.execute(
                """
                UPDATE remediation_proposals
                SET remediation_json = ?
                WHERE proposal_id = ?
                """,
                ('{"recommendation":"altered"}', context["proposal_id"]),
            )
        connection.rollback()
    finally:
        connection.close()


def test_customer_cannot_decide_and_non_owner_cannot_read_case(
    approval_context,
):
    context = approval_context
    with pytest.raises(PermissionError, match="Officer or admin"):
        approvals.list_pending_proposals(
            CUSTOMER_EMAIL,
            CUSTOMER_PASSWORD,
        )

    with pytest.raises(PermissionError, match="Officer or admin"):
        approvals.record_decision(
            context["proposal_id"],
            CUSTOMER_EMAIL,
            CUSTOMER_PASSWORD,
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )

    with pytest.raises(PermissionError, match="not authorized"):
        approvals.get_proposal(
            context["proposal_id"],
            OTHER_CUSTOMER_EMAIL,
            OTHER_CUSTOMER_PASSWORD,
        )
    assert proposal_status(context["proposal_id"]) == approvals.PENDING_REVIEW

    connection = db.get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="not authorized"):
            connection.execute(
                """
                INSERT INTO approval_decisions (
                    decision_id, proposal_id, case_id, source_reading_id,
                    decision, officer_user_id, officer_role
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "forged-customer-decision",
                    context["proposal_id"],
                    context["case_id"],
                    context["source_reading_id"],
                    approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
                    context["customer_id"],
                    "customer",
                ),
            )
        connection.rollback()
    finally:
        connection.close()


def test_unauthenticated_decision_is_rejected(approval_context):
    with pytest.raises(PermissionError, match="Authentication is required"):
        approvals.record_decision(
            approval_context["proposal_id"],
            "",
            "",
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )
    with pytest.raises(PermissionError, match="Authentication failed"):
        approvals.record_decision(
            approval_context["proposal_id"],
            OFFICER_EMAIL,
            "incorrect-password",
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )
    assert proposal_status(approval_context["proposal_id"]) == (
        approvals.PENDING_REVIEW
    )


def test_nonexistent_proposal_is_rejected(approval_context):
    with pytest.raises(LookupError, match="not found"):
        approvals.record_decision(
            "missing-proposal",
            OFFICER_EMAIL,
            OFFICER_PASSWORD,
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )


def test_duplicate_approval_attempt_is_rejected(approval_context):
    context = approval_context
    approvals.record_decision(
        context["proposal_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
        approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
    )

    with pytest.raises(ValueError, match="already finalized"):
        approvals.record_decision(
            context["proposal_id"],
            OFFICER_EMAIL,
            OFFICER_PASSWORD,
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )
    assert len(
        approvals.list_audit_history(
            context["case_id"],
            OFFICER_EMAIL,
            OFFICER_PASSWORD,
        )
    ) == 1


def test_decision_on_finalized_proposal_is_rejected(approval_context):
    context = approval_context
    approvals.record_decision(
        context["proposal_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
        approvals.REJECTED,
        "The package is not supported by the available evidence.",
    )
    with pytest.raises(ValueError, match="already finalized"):
        approvals.record_decision(
            context["proposal_id"],
            ADMIN_EMAIL,
            ADMIN_PASSWORD,
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )


@pytest.mark.parametrize(
    "decision",
    [approvals.REJECTED, approvals.REQUIRES_REVISION],
)
def test_rejection_and_revision_require_reason(approval_context, decision):
    with pytest.raises(ValueError, match="reason is required"):
        approvals.record_decision(
            approval_context["proposal_id"],
            OFFICER_EMAIL,
            OFFICER_PASSWORD,
            decision,
            "   ",
        )
    assert proposal_status(approval_context["proposal_id"]) == (
        approvals.PENDING_REVIEW
    )


def test_decision_and_audit_event_are_created_atomically(approval_context):
    context = approval_context
    decision = approvals.record_decision(
        context["proposal_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
        approvals.REQUIRES_REVISION,
        "Add inspection scope.",
    )
    audit = approvals.list_audit_history(
        context["case_id"],
        OFFICER_EMAIL,
        OFFICER_PASSWORD,
    )

    assert len(audit) == 1
    assert audit[0]["event_type"] == "PROPOSAL_DECIDED"
    assert audit[0]["proposal_id"] == decision["proposal_id"]
    assert audit[0]["decision"] == approvals.REQUIRES_REVISION
    assert audit[0]["reason"] == "Add inspection scope."

    connection = db.get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                """
                UPDATE approval_audit_history
                SET reason = ?
                WHERE audit_id = ?
                """,
                ("changed reason", audit[0]["audit_id"]),
            )
        connection.rollback()
    finally:
        connection.close()


def test_decision_transaction_rolls_back_when_proposal_update_fails(
    approval_context,
):
    context = approval_context
    connection = db.get_connection()
    try:
        connection.execute("""
            CREATE TRIGGER fail_approval_status_update
            BEFORE UPDATE OF status ON remediation_proposals
            BEGIN
                SELECT RAISE(ABORT, 'simulated persistence failure');
            END
        """)
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(ValueError, match="could not be recorded"):
        approvals.record_decision(
            context["proposal_id"],
            OFFICER_EMAIL,
            OFFICER_PASSWORD,
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )

    connection = db.get_connection()
    try:
        decisions = connection.execute(
            "SELECT COUNT(*) FROM approval_decisions"
        ).fetchone()[0]
        audit_events = connection.execute(
            "SELECT COUNT(*) FROM approval_audit_history"
        ).fetchone()[0]
    finally:
        connection.close()

    assert proposal_status(context["proposal_id"]) == approvals.PENDING_REVIEW
    assert decisions == 0
    assert audit_events == 0


def test_no_execution_guard_rejects_decision_when_disabled(
    monkeypatch, approval_context
):
    context = approval_context
    monkeypatch.setattr(approvals, "NO_EXECUTION", False)

    with pytest.raises(RuntimeError, match="review-only"):
        approvals.record_decision(
            context["proposal_id"],
            OFFICER_EMAIL,
            OFFICER_PASSWORD,
            approvals.APPROVED_FOR_PROFESSIONAL_REVIEW,
        )

    assert proposal_status(context["proposal_id"]) == approvals.PENDING_REVIEW


def test_case_and_source_identity_must_match(approval_context):
    context = approval_context
    with pytest.raises(ValueError, match="do not match"):
        approvals.save_remediation_proposal(
            context["case_id"],
            "another-stable-reading-id",
            {"recommendation": "Inspection only"},
            {"level": "low"},
        )


def test_empty_proposal_or_risk_assessment_is_not_saved(approval_context):
    context = approval_context
    with pytest.raises(ValueError, match="non-empty mapping"):
        approvals.save_remediation_proposal(
            context["case_id"],
            context["source_reading_id"],
            {},
            {"level": "low"},
        )
    with pytest.raises(ValueError, match="non-empty mapping"):
        approvals.save_remediation_proposal(
            context["case_id"],
            context["source_reading_id"],
            {"recommendation": "Inspection only"},
            {},
        )


def test_existing_database_records_survive_additive_migration(
    monkeypatch, tmp_path
):
    legacy_path = tmp_path / "legacy.sqlite"
    monkeypatch.setattr(db, "DB_PATH", legacy_path)
    connection = sqlite3.connect(legacy_path)
    connection.execute("""
        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.execute("""
        CREATE TABLE sensor_readings (
            source_reading_id TEXT PRIMARY KEY,
            source_name TEXT NOT NULL,
            source_reading_key TEXT NOT NULL,
            recorded_at TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            evidence_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source_name, source_reading_key)
        )
    """)
    connection.execute("""
        CREATE TABLE alerts (
            alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
            reading_id INTEGER,
            alert_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.execute(
        """
        INSERT INTO users (full_name, email, password_hash)
        VALUES (?, ?, ?)
        """,
        ("Existing Customer", "existing@example.test", "existing-hash"),
    )
    connection.execute(
        """
        INSERT INTO sensor_readings (
            source_reading_id, source_name, source_reading_key,
            recorded_at, evidence_json, evidence_hash
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("stable-existing", "legacy.csv", "17", "2026-12-29", "{}", "hash"),
    )
    connection.execute(
        """
        INSERT INTO alerts (alert_type, severity, message)
        VALUES (?, ?, ?)
        """,
        ("Existing Alert", "Low", "Preserve this history"),
    )
    connection.commit()
    connection.close()

    db.initialize_database()
    connection = db.get_connection()
    try:
        user_count = connection.execute(
            "SELECT COUNT(*) FROM users WHERE email = ?",
            ("existing@example.test",),
        ).fetchone()[0]
        reading_count = connection.execute(
            "SELECT COUNT(*) FROM sensor_readings WHERE source_reading_id = ?",
            ("stable-existing",),
        ).fetchone()[0]
        alert_count = connection.execute(
            "SELECT COUNT(*) FROM alerts WHERE alert_type = ?",
            ("Existing Alert",),
        ).fetchone()[0]
        table_names = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    finally:
        connection.close()

    assert user_count == reading_count == alert_count == 1
    assert {
        "approval_cases",
        "remediation_proposals",
        "approval_decisions",
        "approval_audit_history",
    }.issubset(table_names)
