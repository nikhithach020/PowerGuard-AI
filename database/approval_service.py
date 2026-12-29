import json
import sqlite3
import uuid

from database.auth import verify_password
from database.db import get_connection


PENDING_REVIEW = "PENDING_REVIEW"
APPROVED_FOR_PROFESSIONAL_REVIEW = "APPROVED_FOR_PROFESSIONAL_REVIEW"
REJECTED = "REJECTED"
REQUIRES_REVISION = "REQUIRES_REVISION"

_DECISIONS = {
    APPROVED_FOR_PROFESSIONAL_REVIEW,
    REJECTED,
    REQUIRES_REVISION,
}
_AUTHORIZED_ROLES = {"officer", "admin"}
NO_EXECUTION = True


def _enforce_no_execution():
    if NO_EXECUTION is not True:
        raise RuntimeError("Approval service is review-only.")


def _validate_level2_proposal(proposal):
    _enforce_no_execution()
    if not isinstance(proposal, dict):
        raise ValueError("A structured remediation proposal is required.")
    if proposal.get("execution_status") != "NO_EXECUTION":
        raise ValueError("Proposal execution_status must be NO_EXECUTION.")
    if proposal.get("professional_review_required") is not True:
        raise ValueError("Qualified professional review is required.")

    required_text = (
        "case_id",
        "source_reading_id",
        "hazard_type",
        "recommended_remediation",
        "risk_level",
        "validation_approach",
        "rollback_considerations",
        "professional_review_requirement",
        "expected_impact",
    )
    for field in required_text:
        value = proposal.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Proposal field {field} is required.")

    if proposal["risk_level"] not in {"Critical", "High", "Moderate"}:
        raise ValueError("Proposal risk_level is not supported.")
    risk_assessment = proposal.get("risk_assessment")
    if not isinstance(risk_assessment, dict) or not risk_assessment:
        raise ValueError("A structured risk assessment is required.")
    if risk_assessment.get("risk_level") != proposal["risk_level"]:
        raise ValueError("Proposal and risk assessment classifications differ.")
    if (
        not isinstance(proposal.get("sensor_evidence"), dict)
        or not proposal["sensor_evidence"]
    ):
        raise ValueError("Source sensor evidence is required.")
    for field in ("possible_root_cause", "supporting_evidence"):
        values = proposal.get(field)
        if (
            not isinstance(values, list)
            or not any(
                isinstance(value, str) and value.strip()
                for value in values
            )
        ):
            raise ValueError(f"Proposal field {field} is required.")
    uncertainty = proposal.get("uncertainty")
    if (
        not isinstance(uncertainty, list)
        or not any(isinstance(item, str) and item.strip() for item in uncertainty)
    ):
        raise ValueError("Proposal uncertainty must be documented.")


def save_level2_proposal(proposal):
    """Persist a validated Task Set 1 package through the existing service."""
    _validate_level2_proposal(proposal)
    remediation_json = _json_text(proposal, "Remediation proposal")
    risk_assessment_json = _json_text(
        proposal["risk_assessment"],
        "Risk assessment",
    )

    existing = _find_level2_proposal(
        proposal["case_id"],
        proposal["source_reading_id"],
    )
    if existing is not None:
        if (
            existing["remediation_json"] != remediation_json
            or existing["risk_assessment_json"] != risk_assessment_json
        ):
            raise ValueError(
                "A different proposal already exists for this stable reading."
            )
        return existing["proposal_id"]

    try:
        return save_remediation_proposal(
            proposal["case_id"],
            proposal["source_reading_id"],
            proposal,
            proposal["risk_assessment"],
        )
    except ValueError:
        existing = _find_level2_proposal(
            proposal["case_id"],
            proposal["source_reading_id"],
        )
        if (
            existing is not None
            and existing["remediation_json"] == remediation_json
            and existing["risk_assessment_json"] == risk_assessment_json
        ):
            return existing["proposal_id"]
        raise


def _find_level2_proposal(case_id, source_reading_id):
    connection = get_connection()
    try:
        row = connection.execute(
            """
            SELECT proposal_id, remediation_json, risk_assessment_json
            FROM remediation_proposals
            WHERE case_id = ? AND source_reading_id = ?
            ORDER BY proposal_version DESC
            LIMIT 1
            """,
            (case_id, source_reading_id),
        ).fetchone()
        return dict(row) if row is not None else None
    finally:
        connection.close()


def find_case_id_for_source_reading(source_reading_id):
    """Return the existing officer-assigned case for a stable reading, if any."""
    if not isinstance(source_reading_id, str) or not source_reading_id.strip():
        return None

    connection = get_connection()
    try:
        row = connection.execute(
            """
            SELECT case_id
            FROM approval_cases
            WHERE source_reading_id = ?
            """,
            (source_reading_id,),
        ).fetchone()
        return row["case_id"] if row is not None else None
    finally:
        connection.close()


def _json_text(value, field_name):
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{field_name} must be a non-empty mapping.")

    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must contain valid JSON data.") from error


def _authenticate_actor(connection, email, password):
    if (
        not isinstance(email, str)
        or not email.strip()
        or not isinstance(password, str)
        or not password
    ):
        raise PermissionError("Authentication is required.")

    user = connection.execute(
        """
        SELECT user_id, full_name, email, password_hash, role
        FROM users
        WHERE email = ?
        """,
        (email.strip().lower(),),
    ).fetchone()

    if user is None or not verify_password(password, user["password_hash"]):
        raise PermissionError("Authentication failed.")

    return {
        "user_id": int(user["user_id"]),
        "full_name": user["full_name"],
        "email": user["email"],
        "role": str(user["role"]).strip().lower(),
    }


def _dashboard_actor(connection, user_id):
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise PermissionError("An authenticated dashboard account is required.")

    user = connection.execute(
        """
        SELECT user_id, full_name, email, role
        FROM users
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    if user is None:
        raise PermissionError("Dashboard account is no longer available.")

    return {
        "user_id": int(user["user_id"]),
        "full_name": user["full_name"],
        "email": user["email"],
        "role": str(user["role"]).strip().lower(),
    }


def _require_authorized_officer(actor):
    if actor["role"] not in _AUTHORIZED_ROLES:
        raise PermissionError("Officer or admin authorization is required.")


def _require_case_access(connection, case_id, actor):
    case = connection.execute(
        """
        SELECT case_id, source_reading_id, owner_user_id
        FROM approval_cases
        WHERE case_id = ?
        """,
        (case_id,),
    ).fetchone()

    if case is None:
        raise LookupError("Approval case was not found.")

    if actor["role"] in _AUTHORIZED_ROLES:
        return case
    if (
        actor["role"] != "customer"
        or int(case["owner_user_id"]) != actor["user_id"]
    ):
        raise PermissionError("You are not authorized to access this case.")

    return case


def list_cases_for_user(user_id):
    """List cases visible to the authenticated dashboard account."""
    connection = get_connection()
    try:
        actor = _dashboard_actor(connection, user_id)
        if actor["role"] in _AUTHORIZED_ROLES:
            rows = connection.execute(
                """
                SELECT case_id, source_reading_id, owner_user_id, created_at
                FROM approval_cases
                ORDER BY created_at DESC, case_id
                """
            ).fetchall()
        elif actor["role"] == "customer":
            rows = connection.execute(
                """
                SELECT case_id, source_reading_id, owner_user_id, created_at
                FROM approval_cases
                WHERE owner_user_id = ?
                ORDER BY created_at DESC, case_id
                """,
                (actor["user_id"],),
            ).fetchall()
        else:
            raise PermissionError("This account cannot view approval cases.")
        return [dict(row) for row in rows]
    finally:
        connection.close()


def list_proposals_for_user(user_id):
    """List proposals visible to the authenticated dashboard account."""
    connection = get_connection()
    try:
        actor = _dashboard_actor(connection, user_id)
        if actor["role"] in _AUTHORIZED_ROLES:
            rows = connection.execute(
                """
                SELECT
                    p.proposal_id, p.case_id, p.source_reading_id,
                    p.proposal_version, p.status, p.created_at
                FROM remediation_proposals AS p
                ORDER BY p.created_at DESC, p.proposal_id
                """
            ).fetchall()
        elif actor["role"] == "customer":
            rows = connection.execute(
                """
                SELECT
                    p.proposal_id, p.case_id, p.source_reading_id,
                    p.proposal_version, p.status, p.created_at
                FROM remediation_proposals AS p
                JOIN approval_cases AS c
                  ON c.case_id = p.case_id
                 AND c.source_reading_id = p.source_reading_id
                WHERE c.owner_user_id = ?
                ORDER BY p.created_at DESC, p.proposal_id
                """,
                (actor["user_id"],),
            ).fetchall()
        else:
            raise PermissionError("This account cannot view proposals.")
        return [dict(row) for row in rows]
    finally:
        connection.close()


def list_unassigned_hazard_readings_for_user(user_id):
    """List hazardous sensor readings for officers to assign to an owner."""
    from agents.evidence import remove_simulator_metadata
    from agents.risk_assessment import RiskImpactAssessment

    connection = get_connection()
    try:
        actor = _dashboard_actor(connection, user_id)
        _require_authorized_officer(actor)
        rows = connection.execute(
            """
            SELECT
                r.source_reading_id, r.source_reading_key,
                r.recorded_at, r.evidence_json
            FROM sensor_readings AS r
            WHERE NOT EXISTS (
                SELECT 1
                FROM approval_cases AS c
                WHERE c.source_reading_id = r.source_reading_id
            )
            ORDER BY r.created_at DESC, r.source_reading_id
            """
        ).fetchall()

        unassigned = []
        for row in rows:
            try:
                evidence = json.loads(row["evidence_json"])
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(evidence, dict):
                continue

            hazard_type = RiskImpactAssessment.classify_hazard(
                evidence.get("status"),
                evidence,
            )
            if hazard_type is None:
                continue

            unassigned.append({
                "source_reading_id": row["source_reading_id"],
                "source_reading_key": row["source_reading_key"],
                "recorded_at": row["recorded_at"],
                "hazard_type": hazard_type,
                "sensor_evidence": remove_simulator_metadata(evidence),
            })
        return unassigned
    finally:
        connection.close()


def list_customers_for_case_assignment(user_id):
    """List customer owners for an authenticated officer's assignment form."""
    connection = get_connection()
    try:
        actor = _dashboard_actor(connection, user_id)
        _require_authorized_officer(actor)
        rows = connection.execute(
            """
            SELECT user_id, full_name, email
            FROM users
            WHERE lower(trim(role)) = 'customer'
            ORDER BY full_name, email
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def create_case(
    source_reading_id,
    owner_user_id,
    officer_email,
    officer_password,
):
    """Create a case after an authenticated officer assigns its customer owner."""
    _enforce_no_execution()
    if not isinstance(source_reading_id, str) or not source_reading_id.strip():
        raise ValueError("A stable source reading ID is required.")
    if (
        isinstance(owner_user_id, bool)
        or not isinstance(owner_user_id, int)
        or owner_user_id <= 0
    ):
        raise ValueError("A valid customer user ID is required.")

    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        actor = _authenticate_actor(connection, officer_email, officer_password)
        _require_authorized_officer(actor)

        owner = connection.execute(
            "SELECT user_id, role FROM users WHERE user_id = ?",
            (owner_user_id,),
        ).fetchone()
        if owner is None or str(owner["role"]).strip().lower() != "customer":
            raise ValueError("Approval case owner must be an existing customer.")

        reading = connection.execute(
            """
            SELECT source_reading_id
            FROM sensor_readings
            WHERE source_reading_id = ?
            """,
            (source_reading_id,),
        ).fetchone()
        if reading is None:
            raise LookupError("Stable source reading was not found.")

        case_id = uuid.uuid4().hex
        connection.execute(
            """
            INSERT INTO approval_cases
                (case_id, source_reading_id, owner_user_id)
            VALUES (?, ?, ?)
            """,
            (case_id, source_reading_id, owner_user_id),
        )
        connection.commit()
        return case_id
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def save_remediation_proposal(
    case_id,
    source_reading_id,
    remediation_proposal,
    risk_assessment,
):
    """Persist an immutable recommendation package for a verified case."""
    _enforce_no_execution()
    if not isinstance(case_id, str) or not case_id.strip():
        raise ValueError("A case ID is required.")
    if not isinstance(source_reading_id, str) or not source_reading_id.strip():
        raise ValueError("A stable source reading ID is required.")

    remediation_json = _json_text(
        remediation_proposal,
        "Remediation proposal",
    )
    risk_assessment_json = _json_text(
        risk_assessment,
        "Risk assessment",
    )

    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        case = connection.execute(
            """
            SELECT case_id, source_reading_id
            FROM approval_cases
            WHERE case_id = ? AND source_reading_id = ?
            """,
            (case_id, source_reading_id),
        ).fetchone()
        if case is None:
            raise ValueError("Case and stable reading identity do not match.")

        latest = connection.execute(
            """
            SELECT proposal_version, status
            FROM remediation_proposals
            WHERE case_id = ?
            ORDER BY proposal_version DESC
            LIMIT 1
            """,
            (case_id,),
        ).fetchone()
        if latest is None:
            version = 1
        elif latest["status"] == REQUIRES_REVISION:
            version = int(latest["proposal_version"]) + 1
        else:
            raise ValueError(
                "A new proposal version requires a revision decision."
            )

        proposal_id = uuid.uuid4().hex
        connection.execute(
            """
            INSERT INTO remediation_proposals (
                proposal_id, case_id, source_reading_id,
                proposal_version, remediation_json,
                risk_assessment_json, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                proposal_id,
                case_id,
                source_reading_id,
                version,
                remediation_json,
                risk_assessment_json,
                PENDING_REVIEW,
            ),
        )
        connection.commit()
        return proposal_id
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def list_pending_proposals(officer_email, officer_password):
    """List pending packages for authenticated officers and administrators."""
    connection = get_connection()
    try:
        actor = _authenticate_actor(connection, officer_email, officer_password)
        _require_authorized_officer(actor)
        rows = connection.execute(
            """
            SELECT
                proposal_id, case_id, source_reading_id,
                proposal_version, status, created_at
            FROM remediation_proposals
            WHERE status = ?
            ORDER BY created_at, proposal_id
            """,
            (PENDING_REVIEW,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def get_proposal(proposal_id, actor_email, actor_password):
    """Read the complete package for its owner or an authorized officer."""
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise ValueError("A proposal ID is required.")

    connection = get_connection()
    try:
        actor = _authenticate_actor(connection, actor_email, actor_password)
        row = connection.execute(
            """
            SELECT p.*, c.owner_user_id
            FROM remediation_proposals AS p
            JOIN approval_cases AS c
              ON c.case_id = p.case_id
             AND c.source_reading_id = p.source_reading_id
            WHERE p.proposal_id = ?
            """,
            (proposal_id,),
        ).fetchone()
        if row is None:
            raise LookupError("Remediation proposal was not found.")
        if actor["role"] not in _AUTHORIZED_ROLES and (
            actor["role"] != "customer"
            or int(row["owner_user_id"]) != actor["user_id"]
        ):
            raise PermissionError("You are not authorized to access this proposal.")

        result = dict(row)
        result.pop("owner_user_id")
        result["remediation_proposal"] = json.loads(
            result.pop("remediation_json")
        )
        result["risk_assessment"] = json.loads(
            result.pop("risk_assessment_json")
        )
        return result
    finally:
        connection.close()


def get_proposal_for_user(proposal_id, user_id):
    """Read one proposal within the authenticated dashboard account's scope."""
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise ValueError("A proposal ID is required.")

    connection = get_connection()
    try:
        actor = _dashboard_actor(connection, user_id)
        row = connection.execute(
            """
            SELECT p.*, c.owner_user_id
            FROM remediation_proposals AS p
            JOIN approval_cases AS c
              ON c.case_id = p.case_id
             AND c.source_reading_id = p.source_reading_id
            WHERE p.proposal_id = ?
            """,
            (proposal_id,),
        ).fetchone()
        if row is None:
            raise LookupError("Remediation proposal was not found.")
        if actor["role"] not in _AUTHORIZED_ROLES and (
            actor["role"] != "customer"
            or int(row["owner_user_id"]) != actor["user_id"]
        ):
            raise PermissionError(
                "You are not authorized to access this proposal."
            )

        result = dict(row)
        result.pop("owner_user_id")
        result["remediation_proposal"] = json.loads(
            result.pop("remediation_json")
        )
        result["risk_assessment"] = json.loads(
            result.pop("risk_assessment_json")
        )
        return result
    finally:
        connection.close()


def record_decision(
    proposal_id,
    officer_email,
    officer_password,
    decision,
    reason=None,
):
    """Record an authenticated officer decision; never executes remediation."""
    _enforce_no_execution()
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise ValueError("A proposal ID is required.")
    if not isinstance(decision, str) or decision not in _DECISIONS:
        raise ValueError("Unsupported proposal decision.")
    if decision in {REJECTED, REQUIRES_REVISION} and (
        not isinstance(reason, str) or not reason.strip()
    ):
        raise ValueError("A reason is required for rejection or revision.")

    normalized_reason = reason.strip() if isinstance(reason, str) else None
    decision_id = uuid.uuid4().hex
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        actor = _authenticate_actor(
            connection,
            officer_email,
            officer_password,
        )
        _require_authorized_officer(actor)

        proposal = connection.execute(
            """
            SELECT proposal_id, case_id, source_reading_id,
                   proposal_version, status
            FROM remediation_proposals
            WHERE proposal_id = ?
            """,
            (proposal_id,),
        ).fetchone()
        if proposal is None:
            raise LookupError("Remediation proposal was not found.")
        if proposal["status"] != PENDING_REVIEW:
            raise ValueError("Proposal is already finalized.")

        connection.execute(
            """
            INSERT INTO approval_decisions (
                decision_id, proposal_id, case_id, source_reading_id,
                decision, reason, officer_user_id, officer_role
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                decision_id,
                proposal["proposal_id"],
                proposal["case_id"],
                proposal["source_reading_id"],
                decision,
                normalized_reason,
                actor["user_id"],
                actor["role"],
            ),
        )
        cursor = connection.execute(
            """
            UPDATE remediation_proposals
            SET status = ?
            WHERE proposal_id = ? AND status = ?
            """,
            (decision, proposal_id, PENDING_REVIEW),
        )
        if cursor.rowcount != 1:
            raise ValueError("Proposal is already finalized.")

        saved_decision = connection.execute(
            """
            SELECT decided_at
            FROM approval_decisions
            WHERE decision_id = ?
            """,
            (decision_id,),
        ).fetchone()
        connection.commit()
        return {
            "decision_id": decision_id,
            "proposal_id": proposal["proposal_id"],
            "case_id": proposal["case_id"],
            "source_reading_id": proposal["source_reading_id"],
            "proposal_version": int(proposal["proposal_version"]),
            "decision": decision,
            "reason": normalized_reason,
            "officer_user_id": actor["user_id"],
            "officer_role": actor["role"],
            "decided_at": saved_decision["decided_at"],
        }
    except sqlite3.IntegrityError as error:
        connection.rollback()
        raise ValueError(
            "Decision could not be recorded; proposal may already be finalized."
        ) from error
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def list_decision_history(case_id, actor_email, actor_password):
    connection = get_connection()
    try:
        actor = _authenticate_actor(connection, actor_email, actor_password)
        _require_case_access(connection, case_id, actor)
        rows = connection.execute(
            """
            SELECT
                decision_id, proposal_id, case_id, source_reading_id,
                decision, reason, officer_user_id, officer_role, decided_at
            FROM approval_decisions
            WHERE case_id = ?
            ORDER BY decided_at, decision_id
            """,
            (case_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def list_decision_history_for_user(case_id, user_id):
    connection = get_connection()
    try:
        actor = _dashboard_actor(connection, user_id)
        _require_case_access(connection, case_id, actor)
        rows = connection.execute(
            """
            SELECT
                d.decision_id, d.proposal_id, d.case_id, d.source_reading_id,
                d.decision, d.reason, d.officer_user_id, d.officer_role,
                d.decided_at, u.full_name AS officer_name
            FROM approval_decisions AS d
            JOIN users AS u ON u.user_id = d.officer_user_id
            WHERE d.case_id = ?
            ORDER BY d.decided_at, d.decision_id
            """,
            (case_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def list_audit_history(case_id, actor_email, actor_password):
    connection = get_connection()
    try:
        actor = _authenticate_actor(connection, actor_email, actor_password)
        _require_case_access(connection, case_id, actor)
        rows = connection.execute(
            """
            SELECT
                audit_id, event_id, event_type, proposal_id, case_id,
                source_reading_id, proposal_version, actor_user_id,
                actor_role, decision, reason, occurred_at
            FROM approval_audit_history
            WHERE case_id = ?
            ORDER BY audit_id
            """,
            (case_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def list_audit_history_for_user(case_id, user_id):
    connection = get_connection()
    try:
        actor = _dashboard_actor(connection, user_id)
        _require_case_access(connection, case_id, actor)
        rows = connection.execute(
            """
            SELECT
                a.audit_id, a.event_id, a.event_type, a.proposal_id, a.case_id,
                a.source_reading_id, a.proposal_version, a.actor_user_id,
                a.actor_role, a.decision, a.reason, a.occurred_at,
                u.full_name AS actor_name
            FROM approval_audit_history AS a
            JOIN users AS u ON u.user_id = a.actor_user_id
            WHERE a.case_id = ?
            ORDER BY a.audit_id
            """,
            (case_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()
