
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agents.orchestrator import AgentOrchestrator


DATA_PATH = PROJECT_ROOT / "data" / "detected_hazards.csv"


print("\n======================================")
print(" POWERGUARD AI DELEGATION TEST")
print("======================================")


try:

    orchestrator = AgentOrchestrator(DATA_PATH)

    reading_index = 111

    # Controlled AI decisions for testing delegation
    decisions = [
        {
            "confidence_level": "Moderate",
            "decision": "request_more_investigation",
            "evidence_quality": "Additional evidence review requested.",
            "missing_information": [
                "Circuit load rating",
                "Duration of elevated temperature"
            ],
            "inconsistencies": [],
            "reasoning": (
                "The available evidence needs further investigation."
            ),
            "ai_status": "Success"
        },
        {
            "confidence_level": "Low",
            "decision": "escalate_for_human_review",
            "evidence_quality": "Uncertainty remains after follow-up.",
            "missing_information": [],
            "inconsistencies": [],
            "reasoning": (
                "Human inspection is required."
            ),
            "ai_status": "Success"
        }
    ]

    assessment_count = {"value": 0}

    def controlled_assessment(
        investigation_report,
        diagnosis_report
    ):

        index = assessment_count["value"]
        assessment_count["value"] += 1

        print(
            "\nControlled Confidence Assessment:",
            index + 1
        )

        return decisions[index]

    # Temporarily replace confidence assessment for this test
    orchestrator.confidence_agent.assess = controlled_assessment

    print("\nTesting forced follow-up delegation...")
    print("Reading:", reading_index)

    final_report = orchestrator.run_workflow(reading_index)

    # Verify two confidence assessments occurred
    assert assessment_count["value"] == 2, (
        "Expected exactly two confidence assessments."
    )

    # Verify exactly one review round
    assert final_report["review_rounds"] == 1, (
        "Follow-up review was not executed."
    )

    # Verify final escalation
    assert final_report["orchestrator_decision"] == (
        "Human review required - review limit reached"
    ), "Unexpected final orchestrator decision."

    # Verify follow-up investigation actually ran
    assert (
        final_report["investigation"]["investigation_type"]
        == "Follow-up investigation"
    ), "Follow-up investigation did not execute."

    # Verify diagnosis was reviewed
    assert (
        final_report["diagnosis"]["review_type"]
        == "Diagnosis review"
    ), "Diagnosis review did not execute."

    # Verify collaboration trace
    trace = final_report["agent_trace"]

    investigation_followup = any(
        event.get("agent") == "Investigation Agent"
        and event.get("stage") == "Follow-up Review"
        for event in trace
    )

    diagnosis_followup = any(
        event.get("agent") == "Diagnosis Agent"
        and event.get("stage") == "Follow-up Review"
        for event in trace
    )

    if not investigation_followup:
        raise AssertionError(
            "Investigation follow-up missing from trace."
        )

    if not diagnosis_followup:
        raise AssertionError(
            "Diagnosis review missing from trace."
        )

    print("\n========== DELEGATION RESULTS ==========")

    print("Confidence assessments:", assessment_count["value"])
    print("Review rounds:", final_report["review_rounds"])
    print("Investigation follow-up: PASSED")
    print("Diagnosis review: PASSED")
    print("Final escalation: PASSED")

    print("\n========== AGENT TRACE ==========")

    for event in trace:
        print(
            event.get("stage"),
            "|",
            event.get("agent"),
            "|",
            event.get("action")
        )

    print("\nALL AGENT DELEGATION TESTS PASSED!")

except Exception as error:

    print("\nAGENT DELEGATION TEST FAILED!")
    print("Error:", error)

    raise
