
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agents.confidence_agent import ConfidenceAgent


print("\n======================================")
print(" POWERGUARD AI CONFIDENCE AGENT TEST")
print("======================================")

try:

    agent = ConfidenceAgent()

    # Simulated report from Investigation Agent
    investigation_report = {
        "scenario": "developing_fire",
        "status": "Fire Hazard",
        "evidence": [
            "High current detected: 18.5 A",
            "High temperature detected: 72 °C",
            "Grounding status is marked abnormal."
        ],
        "gemini_analysis": (
            "The readings indicate possible overheating "
            "and abnormal electrical conditions."
        ),
        "ai_status": "Success"
    }

    # Simulated report from Diagnosis Agent
    diagnosis_report = {
        "status": "Fire Hazard",
        "possible_causes": [
            "Possible circuit overload",
            "Possible overheating or poor connection"
        ],
        "supporting_evidence": [
            "Current reading: 18.5 A",
            "Temperature reading: 72 °C"
        ],
        "gemini_diagnosis": (
            "Circuit overload and overheating are possible "
            "explanations. Further inspection is required."
        ),
        "ai_status": "Success"
    }

    print("\nInitializing Confidence Agent...")

    print("\nSending reports for independent AI assessment...")

    report = agent.assess(
        investigation_report,
        diagnosis_report
    )

    print("\n========== AI CONFIDENCE REPORT ==========")

    print("\nAI Status:", report["ai_status"])

    print(
        "\nConfidence Level:",
        report["confidence_level"]
    )

    print("\nOrchestrator Decision:", report["decision"])

    print("\nEvidence Quality:")
    print(report["evidence_quality"])

    print("\nMissing Information:")

    for item in report["missing_information"]:
        print("-", item)

    print("\nInconsistencies:")

    for item in report["inconsistencies"]:
        print("-", item)

    print("\nAI Reasoning:")
    print(report["reasoning"])

    print("\nAssessment Type:", report["assessment_type"])

    # Validate the agent's output
    assert report["confidence_level"] in [
        "High",
        "Moderate",
        "Low",
        "Insufficient Evidence"
    ]

    assert report["decision"] in [
        "accept_current_assessment",
        "request_more_investigation",
        "request_diagnosis_review",
        "escalate_for_human_review"
    ]

    assert report["ai_status"] == "Success"

    print("\nCONFIDENCE AI AGENT TEST PASSED!")

except Exception as error:

    print("\nCONFIDENCE AI AGENT TEST FAILED!")
    print("Error:", error)
