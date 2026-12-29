import json

import pytest

from agents.confidence_agent import ConfidenceAgent


class FakeModels:
    def __init__(self, response_text):
        self.response_text = response_text
        self.prompts = []

    def generate_content(self, model, contents):
        self.prompts.append(contents)
        if isinstance(self.response_text, Exception):
            raise self.response_text
        return type("Response", (), {"text": self.response_text})()


class FakeClient:
    def __init__(self, response_text):
        self.models = FakeModels(response_text)


def make_agent(response):
    agent = ConfidenceAgent.__new__(ConfidenceAgent)
    agent.client = FakeClient(response)
    agent.model = "mock-model"
    agent.allowed_confidence_levels = [
        "High",
        "Moderate",
        "Low",
        "Insufficient Evidence",
    ]
    agent.allowed_decisions = [
        "accept_current_assessment",
        "request_more_investigation",
        "request_diagnosis_review",
        "escalate_for_human_review",
    ]
    return agent


def reports():
    return (
        {
            "scenario": "scenario-label-must-not-leak",
            "evidence": ["High temperature detected"],
        },
        {
            "possible_causes": ["Possible overheating"],
        },
    )


def test_valid_confidence_response_and_scenario_exclusion():
    response = json.dumps({
        "confidence_level": "Moderate",
        "decision": "escalate_for_human_review",
        "evidence_quality": "Sensor support is incomplete.",
        "missing_information": ["Circuit rating"],
        "inconsistencies": [],
        "reasoning": "A qualified human should review the evidence.",
    })
    agent = make_agent(response)

    result = agent.assess(*reports())

    assert result["ai_status"] == "Success"
    assert result["confidence_level"] == "Moderate"
    assert result["decision"] == "escalate_for_human_review"
    assert "scenario-label-must-not-leak" not in agent.client.models.prompts[0]


@pytest.mark.parametrize(
    "response",
    [
        "not valid json",
        json.dumps({
            "confidence_level": "Certain",
            "decision": "accept_current_assessment",
        }),
        json.dumps({
            "confidence_level": "Low",
            "decision": "run_remediation",
        }),
    ],
)
def test_malformed_or_unsupported_confidence_response_escalates(response):
    result = make_agent(response).assess(*reports())

    assert result["ai_status"] == "Failed"
    assert result["confidence_level"] == "Insufficient Evidence"
    assert result["decision"] == "escalate_for_human_review"
    assert "Human review" in result["reasoning"]


def test_gemini_exception_escalates_without_losing_evidence():
    investigation, diagnosis = reports()
    agent = make_agent(RuntimeError("mock Gemini failure"))

    result = agent.assess(investigation, diagnosis)

    assert result["decision"] == "escalate_for_human_review"
    assert result["supporting_evidence"] == investigation["evidence"]
