from __future__ import annotations

from typing import Any

import streamlit as st

from agents.evidence import remove_simulator_metadata
from database import approval_service


_DECISIONS = {
    "Approve for professional review": (
        approval_service.APPROVED_FOR_PROFESSIONAL_REVIEW
    ),
    "Reject proposal": approval_service.REJECTED,
    "Request revision": approval_service.REQUIRES_REVISION,
}


def _items(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if item is not None and str(item)]
    if value is None or value == "":
        return []
    return [str(value)]


def _clear_form_secret(key: str) -> None:
    clear_key = f"{key}_clear_next_run"
    if st.session_state.get(clear_key):
        st.session_state[key] = ""
        del st.session_state[clear_key]


def _display_items(label: str, values: Any, empty_text: str) -> None:
    st.markdown(f"#### {label}")
    items = _items(values)
    if not items:
        st.caption(empty_text)
        return
    for item in items:
        st.text(f"• {item}")


def _source_id_for_report(report: dict[str, Any]) -> str | None:
    source_id = report.get("source_reading_id")
    if isinstance(source_id, str) and source_id:
        return source_id
    investigation = report.get("investigation")
    if isinstance(investigation, dict):
        source_id = investigation.get("source_reading_id")
        if isinstance(source_id, str) and source_id:
            return source_id
    return None


def _latest_level2_reports(
    reports: Any,
    visible_source_ids: set[str],
    proposal_source_ids: set[str],
) -> list[tuple[str, dict[str, Any]]]:
    if not isinstance(reports, list):
        return []

    latest: dict[str, dict[str, Any]] = {}
    for record in reports:
        if not isinstance(record, dict):
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            continue
        source_id = _source_id_for_report(report)
        if source_id is None or source_id not in visible_source_ids:
            continue
        if source_id in proposal_source_ids:
            continue

        level2 = report.get("level2_proposal")
        if isinstance(level2, dict):
            status = level2.get("status")
            if status == "failed":
                display_status = "Proposal generation failed"
            elif status == "not_generated" and (
                "case" in str(level2.get("reason", "")).lower()
            ):
                display_status = "Case assignment required"
            else:
                continue
            latest[source_id] = {
                "status": display_status,
                "reason": level2.get("reason", "No further details available."),
                "recorded_at": record.get("generated_at", "Not available"),
            }
        elif report.get("workflow_status") == "AI workflow failed":
            latest[source_id] = {
                "status": "Proposal generation failed",
                "reason": report.get("error", "Workflow failure."),
                "recorded_at": record.get("generated_at", "Not available"),
            }
    return list(latest.items())


def _render_case_assignment(
    current_user: dict[str, Any],
) -> list[dict[str, Any]]:
    user_id = int(current_user["user_id"])
    try:
        unassigned = approval_service.list_unassigned_hazard_readings_for_user(
            user_id
        )
    except Exception as error:
        st.error(f"Unable to load unassigned hazardous readings: {error}")
        return []

    st.markdown("### Hazardous readings requiring case assignment")
    st.caption(
        "A case must be assigned to an existing customer before a proposal "
        "can be persisted. Assignment does not replay a reading already "
        "checkpointed by monitoring."
    )
    if not unassigned:
        st.info("No unassigned hazardous readings are available.")
        return []

    for reading in unassigned:
        with st.container(border=True):
            st.markdown(
                f"**{reading.get('hazard_type', 'Hazard indication')}** · "
                f"reading `{reading.get('source_reading_key', 'unknown')}`"
            )
            st.caption(
                f"Stable reading ID: `{reading.get('source_reading_id', 'unknown')}`"
            )
            st.caption(f"Recorded: {reading.get('recorded_at', 'Not available')}")
            st.json(
                remove_simulator_metadata(
                    reading.get("sensor_evidence", {})
                )
            )

    try:
        customers = approval_service.list_customers_for_case_assignment(user_id)
    except Exception as error:
        st.error(f"Unable to load customer accounts for assignment: {error}")
        return unassigned

    if not customers:
        st.warning(
            "No customer accounts are available. An administrator must "
            "provision a customer account before assignment."
        )
        return unassigned

    reading_by_label = {
        (
            f"{item['source_reading_key']} · "
            f"{item['hazard_type']} · {item['source_reading_id'][:12]}"
        ): item
        for item in unassigned
    }
    customer_by_label = {
        f"{customer['full_name']} · {customer['email']}": customer
        for customer in customers
    }
    form_key = f"level2_case_assignment_{user_id}"
    password_key = f"{form_key}_password"
    _clear_form_secret(password_key)

    with st.form(form_key, clear_on_submit=True):
        reading_label = st.selectbox(
            "Hazardous reading",
            list(reading_by_label),
            key=f"{form_key}_reading",
        )
        customer_label = st.selectbox(
            "Assign case to customer",
            list(customer_by_label),
            key=f"{form_key}_customer",
        )
        password = st.text_input(
            "Re-enter officer password",
            type="password",
            key=password_key,
        )
        confirmed = st.checkbox(
            "I confirm this case assignment and customer owner.",
            key=f"{form_key}_confirm",
        )
        submitted = st.form_submit_button(
            "Assign case",
            type="primary",
            key=f"{form_key}_submit",
        )

    if submitted:
        if not confirmed:
            st.error("Confirm the case assignment before submitting.")
        elif not password:
            st.error("Re-enter your officer password to authorize assignment.")
        else:
            reading = reading_by_label[reading_label]
            customer = customer_by_label[customer_label]
            try:
                case_id = approval_service.create_case(
                    reading["source_reading_id"],
                    int(customer["user_id"]),
                    current_user["email"],
                    password,
                )
            except Exception as error:
                st.session_state[f"{form_key}_feedback"] = (
                    "error",
                    f"Case assignment failed: {error}",
                )
            else:
                st.session_state[f"{form_key}_feedback"] = (
                    "success",
                    f"Case assigned: {case_id}. Monitoring does not replay "
                    "readings already past its checkpoint.",
                )
            st.session_state[f"{password_key}_clear_next_run"] = True
            st.rerun()

    feedback = st.session_state.get(f"{form_key}_feedback")
    if isinstance(feedback, tuple) and len(feedback) == 2:
        if feedback[0] == "success":
            st.success(feedback[1])
        else:
            st.error(feedback[1])
        del st.session_state[f"{form_key}_feedback"]

    return unassigned


def _render_decision_form(proposal_id: str, current_user: dict[str, Any]) -> None:
    key = f"level2_decision_{proposal_id}"
    password_key = f"{key}_password"
    _clear_form_secret(password_key)

    st.markdown("#### Record officer decision")
    st.caption(
        "Approval is for qualified professional review only. It does not "
        "authorize electrical work."
    )
    with st.form(key, clear_on_submit=True):
        decision_label = st.selectbox(
            "Decision",
            list(_DECISIONS),
            key=f"{key}_decision",
        )
        reason = st.text_area(
            "Reason (required for rejection or revision)",
            key=f"{key}_reason",
        )
        password = st.text_input(
            "Re-enter officer password",
            type="password",
            key=password_key,
        )
        confirmed = st.checkbox(
            "I confirm this decision for professional review only.",
            key=f"{key}_confirm",
        )
        submitted = st.form_submit_button(
            "Record decision",
            type="primary",
            key=f"{key}_submit",
        )

    if not submitted:
        return
    if not confirmed:
        st.error("Confirm the decision before submitting.")
        return
    if not password:
        st.error("Re-enter your password to authorize this decision.")
        return

    decision = _DECISIONS[decision_label]
    if decision != approval_service.APPROVED_FOR_PROFESSIONAL_REVIEW and not reason.strip():
        st.error("A reason is required to reject or request a revision.")
        return

    try:
        saved = approval_service.record_decision(
            proposal_id,
            current_user["email"],
            password,
            decision,
            reason,
        )
    except Exception as error:
        st.session_state[f"{key}_feedback"] = (
            "error",
            f"Decision was not recorded: {error}",
        )
    else:
        st.session_state[f"{key}_feedback"] = (
            "success",
            f"{saved['decision']} recorded by {current_user['full_name']} "
            f"at {saved['decided_at']}.",
        )
    st.session_state[f"{password_key}_clear_next_run"] = True
    st.rerun()


def _render_proposal(
    proposal_id: str,
    current_user: dict[str, Any],
    reports: Any,
    role: str,
) -> None:
    try:
        complete = approval_service.get_proposal_for_user(
            proposal_id,
            int(current_user["user_id"]),
        )
    except Exception as error:
        st.error(f"Unable to load proposal details: {error}")
        return

    proposal = complete.get("remediation_proposal")
    risk = complete.get("risk_assessment")
    if not isinstance(proposal, dict) or not isinstance(risk, dict):
        st.error("This proposal has malformed or incomplete stored data.")
        return

    decision_form_key = f"level2_decision_{proposal_id}"
    _clear_form_secret(f"{decision_form_key}_password")
    feedback = st.session_state.get(f"{decision_form_key}_feedback")
    if isinstance(feedback, tuple) and len(feedback) == 2:
        if feedback[0] == "success":
            st.success(feedback[1])
        else:
            st.error(feedback[1])
        del st.session_state[f"{decision_form_key}_feedback"]

    st.success("Proposal generated")
    status = str(complete.get("status", "Unknown"))
    status_labels = {
        approval_service.PENDING_REVIEW: "Pending human review",
        approval_service.APPROVED_FOR_PROFESSIONAL_REVIEW:
            "Approved for professional review",
        approval_service.REJECTED: "Rejected",
        approval_service.REQUIRES_REVISION: "Revision requested",
    }
    st.info(f"Proposal status: {status_labels.get(status, 'Unknown status')}")
    st.warning(
        "NO_EXECUTION — this dashboard records a recommendation and human "
        "review decision only. No electrical work or device control is performed.",
        title="Safety boundary",
    )

    st.markdown("### Case and source")
    st.write(f"Case ID: {complete.get('case_id', 'Not available')}")
    st.write(
        "Stable reading ID: "
        f"{complete.get('source_reading_id', 'Not available')}"
    )
    st.write(f"Hazard classification: {proposal.get('hazard_type', 'Not available')}")
    st.write(f"Risk level: {proposal.get('risk_level', 'Not available')}")
    st.caption(f"Proposal version: {complete.get('proposal_version', 'Unknown')}")
    st.caption(f"Proposal created: {complete.get('created_at', 'Not available')}")

    workflow_report = None
    source_id = complete.get("source_reading_id")
    if isinstance(reports, list):
        for record in reversed(reports):
            if not isinstance(record, dict):
                continue
            candidate = record.get("report")
            if (
                isinstance(candidate, dict)
                and _source_id_for_report(candidate) == source_id
            ):
                workflow_report = candidate
                break

    st.markdown("### Sensor readings and supporting evidence")
    st.json(
        remove_simulator_metadata(
            proposal.get("sensor_evidence", {})
        )
    )
    _display_items(
        "Supporting evidence",
        proposal.get("supporting_evidence"),
        "No supporting evidence was stored.",
    )

    investigation = (
        workflow_report.get("investigation", {})
        if isinstance(workflow_report, dict)
        else {}
    )
    diagnosis = (
        workflow_report.get("diagnosis", {})
        if isinstance(workflow_report, dict)
        else {}
    )
    confidence = (
        workflow_report.get("confidence", {})
        if isinstance(workflow_report, dict)
        else {}
    )
    if not isinstance(investigation, dict):
        investigation = {}
    if not isinstance(diagnosis, dict):
        diagnosis = {}
    if not isinstance(confidence, dict):
        confidence = {}

    st.markdown("### Investigation and diagnosis")
    findings = (
        investigation.get("conclusion")
        or investigation.get("gemini_analysis")
        or "Investigation details are not present in the report history."
    )
    st.text(str(findings))
    _display_items(
        "Investigation findings",
        investigation.get("evidence"),
        "No investigation findings are available.",
    )
    st.markdown("#### Possible root-cause hypotheses")
    st.caption("These are hypotheses, not confirmed physical faults.")
    _display_items(
        "Possible causes",
        proposal.get("possible_root_cause"),
        "No possible cause was recorded.",
    )
    confidence_level = confidence.get(
        "confidence_level",
        risk.get("diagnosis_confidence", "Not available"),
    )
    st.write(f"Diagnosis confidence: {confidence_level}")

    st.markdown("### Recommendation and risk")
    st.write(
        f"Recommended remediation: "
        f"{proposal.get('recommended_remediation', 'Not available')}"
    )
    st.write(
        f"Recommendation reasoning: "
        f"{proposal.get('recommendation_reasoning', 'Not available')}"
    )
    _display_items(
        "Potential consequences",
        risk.get("potential_consequences"),
        "No consequences were recorded.",
    )
    st.write(
        f"Risk if unresolved: {risk.get('risk_if_unresolved', 'Not available')}"
    )
    st.write(
        f"Expected impact: "
        f"{proposal.get('expected_impact', risk.get('expected_impact', 'Not available'))}"
    )
    st.write(
        f"Validation approach: "
        f"{proposal.get('validation_approach', 'Not available')}"
    )
    st.write(
        f"Rollback considerations: "
        f"{proposal.get('rollback_considerations', 'Not available')}"
    )
    _display_items(
        "Uncertainty and evidence limitations",
        proposal.get("uncertainty", risk.get("evidence_limitations")),
        "No limitations were recorded.",
    )
    st.info(
        proposal.get(
            "professional_review_requirement",
            "Qualified electrician review is required.",
        )
    )

    try:
        decisions = approval_service.list_decision_history_for_user(
            complete["case_id"],
            int(current_user["user_id"]),
        )
        audit = approval_service.list_audit_history_for_user(
            complete["case_id"],
            int(current_user["user_id"]),
        )
    except Exception as error:
        st.error(f"Unable to load approval history: {error}")
        decisions = []
        audit = []

    with st.expander("Decision and audit history", expanded=bool(decisions)):
        if not decisions:
            st.caption("No human decision has been recorded.")
        for item in decisions:
            st.write(
                f"{item.get('decision', 'Unknown decision')} — "
                f"{item.get('officer_name', 'Unknown officer')} "
                f"({item.get('officer_role', 'Unknown role')}) at "
                f"{item.get('decided_at', 'Unknown time')}"
            )
            if item.get("reason"):
                st.text(f"Reason: {item['reason']}")
        if audit:
            st.markdown("#### Append-only audit events")
            for event in audit:
                st.text(
                    f"{event.get('event_type', 'Event')} · "
                    f"{event.get('actor_name', 'Unknown officer')} · "
                    f"{event.get('actor_role', 'Unknown role')} · "
                    f"{event.get('decision', 'Unknown decision')} · "
                    f"{event.get('occurred_at', 'Unknown time')}"
                )

    if role in {"officer", "admin"} and status == approval_service.PENDING_REVIEW:
        _render_decision_form(proposal_id, current_user)


def render_level2_center(
    current_user: Any,
    reports: Any = None,
) -> None:
    st.subheader("Level 2 Remediation & Approval Center")
    st.warning(
        "NO_EXECUTION — approval is only for qualified professional review. "
        "There is no electrical actuation or remote device control.",
        title="Safety boundary",
    )
    st.caption(
        "New proposals appear through the dashboard's existing five-second "
        "refresh. Normal readings remain silent."
    )

    if not isinstance(current_user, dict):
        st.error("An authenticated account is required to view this section.")
        return
    try:
        user_id = int(current_user["user_id"])
    except (KeyError, TypeError, ValueError):
        st.error("The authenticated account identity is invalid.")
        return
    role = str(current_user.get("role", "")).strip().lower()

    try:
        cases = approval_service.list_cases_for_user(user_id)
        proposals = approval_service.list_proposals_for_user(user_id)
    except Exception as error:
        st.error(f"Unable to load Level 2 records: {error}")
        return

    visible_source_ids = {
        case["source_reading_id"]
        for case in cases
        if isinstance(case.get("source_reading_id"), str)
    }
    proposal_source_ids = {
        item["source_reading_id"]
        for item in proposals
        if isinstance(item.get("source_reading_id"), str)
    }

    if role in {"officer", "admin"}:
        unassigned = _render_case_assignment(current_user)
        visible_source_ids.update(
            item["source_reading_id"]
            for item in unassigned
            if isinstance(item.get("source_reading_id"), str)
        )
    else:
        st.info(
            "Only authorized officers and administrators can assign hazardous "
            "readings to customer cases."
        )

    visible_reports = _latest_level2_reports(
        reports,
        visible_source_ids,
        proposal_source_ids,
    )
    for source_id, record in visible_reports:
        with st.container(border=True):
            st.warning(
                f"{record['status']} · stable reading `{source_id}`",
                title=record["status"],
            )
            st.text(str(record.get("reason", "No further details available.")))
            st.caption(f"Workflow record: {record.get('recorded_at', 'Unknown')}")
            if record["status"] == "Case assignment required":
                st.info(
                    "Assigning a case now does not replay a reading that has "
                    "already passed the monitoring checkpoint."
                )

    st.markdown("### Proposals")
    if not proposals:
        st.info("No proposals are available for this account.")
        return

    label_to_proposal = {
        (
            f"{item.get('status', 'Unknown')} · "
            f"version {item.get('proposal_version', '?')} · "
            f"{item.get('source_reading_id', 'unknown')[:16]}"
        ): item
        for item in proposals
    }
    selected_label = st.selectbox(
        "Select a proposal",
        list(label_to_proposal),
        key=f"level2_proposal_select_{user_id}",
    )
    selected = label_to_proposal[selected_label]
    _render_proposal(
        selected["proposal_id"],
        current_user,
        reports,
        role,
    )
