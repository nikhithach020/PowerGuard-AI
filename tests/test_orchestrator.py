import pandas as pd
import pytest

import agents.orchestrator as orchestrator_module
from agents.orchestrator import AgentOrchestrator


class StubInvestigation:
    def __init__(self, calls):
        self.df = pd.DataFrame([{}])
        self.calls = calls

    def refresh_data(self):
        return None

    def investigate(self, row_index, **kwargs):
        self.calls.append(("investigation", kwargs.get("follow_up_question")))
        follow_up = kwargs.get("follow_up_question") is not None
        return {
            "ai_status": "Success",
            "scenario": "orchestrator-scenario-label",
            "status": "Fire Hazard",
            "evidence": ["High temperature detected"],
            "investigation_type": (
                "Follow-up investigation" if follow_up
                else "Initial investigation"
            ),
        }


class StubDiagnosis:
    def __init__(self, calls):
        self.df = pd.DataFrame([{}])
        self.calls = calls

    def refresh_data(self):
        return None

    def diagnose(self, row_index, **kwargs):
        self.calls.append(("diagnosis", kwargs.get("review_question")))
        follow_up = kwargs.get("review_question") is not None
        return {
            "ai_status": "Success",
            "possible_causes": ["Possible overheating"],
            "supporting_evidence": ["High temperature detected"],
            "review_type": "Diagnosis review" if follow_up else "Initial",
        }


class StubConfidence:
    def __init__(self, calls, results):
        self.calls = calls
        self.results = list(results)

    def assess(self, investigation, diagnosis):
        self.calls.append(("confidence", investigation, diagnosis))
        return self.results.pop(0)


def build_orchestrator(confidence_results, calls):
    orchestrator = AgentOrchestrator.__new__(AgentOrchestrator)
    orchestrator.investigation_agent = StubInvestigation(calls)
    orchestrator.diagnosis_agent = StubDiagnosis(calls)
    orchestrator.confidence_agent = StubConfidence(calls, confidence_results)
    return orchestrator


def confidence_result(decision, status="Success"):
    return {
        "ai_status": status,
        "decision": decision,
        "reasoning": "Review available evidence.",
        "missing_information": ["Circuit rating"],
    }


def test_orchestrator_delegates_once_and_preserves_reports_without_actions(
    monkeypatch,
):
    calls = []
    alerts = []

    def fake_alert(report, source_reading_id=None):
        alerts.append((report, source_reading_id))
        return {"success": False, "message": "No alert required"}

    monkeypatch.setattr(orchestrator_module, "generate_alert", fake_alert)
    orchestrator = build_orchestrator(
        [
            confidence_result("request_more_investigation"),
            confidence_result("escalate_for_human_review"),
        ],
        calls,
    )

    report = orchestrator.run_workflow(0)

    assert [call[0] for call in calls] == [
        "investigation",
        "diagnosis",
        "confidence",
        "investigation",
        "diagnosis",
        "confidence",
    ]
    assert report["review_rounds"] == 1
    assert report["orchestrator_decision"] == (
        "Human review required - review limit reached"
    )
    assert report["investigation"]["evidence"] == [
        "High temperature detected"
    ]
    assert report["diagnosis"]["possible_causes"] == [
        "Possible overheating"
    ]
    assert report["workflow_status"] == "Completed"
    assert len(alerts) == 1
    assert alerts[0][0]["investigation"] == report["investigation"]
    assert alerts[0][0]["diagnosis"] == report["diagnosis"]
    assert alerts[0][1] is None


def test_orchestrator_escalates_agent_failure_and_enforces_no_execution(
    monkeypatch,
):
    calls = []
    monkeypatch.setattr(
        orchestrator_module,
        "generate_alert",
        lambda report, source_reading_id=None: {
            "success": False,
            "message": "No alert required",
        },
    )
    orchestrator = build_orchestrator(
        [confidence_result("accept_current_assessment", status="Failed")],
        calls,
    )

    report = orchestrator.run_workflow(0)

    assert report["orchestrator_decision"] == "Human review required"
    assert report["review_rounds"] == 0
    assert [call[0] for call in calls] == [
        "investigation",
        "diagnosis",
        "confidence",
    ]

    monkeypatch.setattr(orchestrator_module, "NO_EXECUTION", False)
    with pytest.raises(RuntimeError, match="Physical execution is disabled"):
        orchestrator.run_workflow(0)
