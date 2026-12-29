import json

import pandas as pd

from agents.confidence_agent import ConfidenceAgent
from agents.diagnosis_agent import DiagnosisAgent
from agents.investigation_agent import InvestigationAgent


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


def make_dataset(path):
    pd.DataFrame([{
        "reading_id": 41,
        "timestamp": "2026-12-22 10:41:00",
        "scenario": "simulator_only_label",
        "status": "Fire Hazard",
        "voltage": 230.0,
        "current": 18.5,
        "temperature": 72.0,
        "leakage_current": 0.8,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
        "warning_type": "Fire Hazard",
        "temperature_change": 4.2,
        "current_change": 1.1,
        "leakage_change": 0.0,
        "trend_evidence": "Temperature and current are increasing together"
    }]).to_csv(path, index=False)
    return str(path)


def make_agent(agent_type, path, response_text):
    agent = agent_type.__new__(agent_type)
    agent.data_path = path
    agent.df = pd.read_csv(path)
    agent.client = FakeClient(response_text)
    agent.model = "mock-model"
    return agent


def test_investigation_preserves_sensor_evidence_but_not_scenario_in_prompt(
    tmp_path
):
    path = make_dataset(tmp_path / "readings.csv")
    agent = make_agent(InvestigationAgent, path, "Investigation complete")

    report = agent.investigate(
        0,
        previous_report={"scenario": "simulator_only_label"}
    )

    assert report["scenario"] == "simulator_only_label"
    assert report["sensor_evidence"]["reading_id"] == 41
    assert report["sensor_evidence"]["current"] == 18.5
    assert "scenario" not in report["sensor_evidence"]
    assert "simulator_only_label" not in agent.client.models.prompts[0]


def test_diagnosis_and_confidence_prompts_remove_nested_scenario_metadata(
    tmp_path
):
    path = make_dataset(tmp_path / "readings.csv")
    diagnosis = make_agent(
        DiagnosisAgent,
        path,
        "Possible overheating; inspection needed"
    )
    diagnosis.diagnose(
        0,
        investigation_report={
            "scenario": "simulator_only_label",
            "evidence": ["High temperature detected"]
        },
        previous_report={
            "nested": {"scenario_label": "simulator_only_label"}
        }
    )
    diagnosis_prompt = diagnosis.client.models.prompts[0]
    assert "simulator_only_label" not in diagnosis_prompt

    confidence = ConfidenceAgent.__new__(ConfidenceAgent)
    confidence.client = FakeClient(json.dumps({
        "confidence_level": "Moderate",
        "decision": "escalate_for_human_review",
        "evidence_quality": "Some supporting evidence",
        "missing_information": [],
        "inconsistencies": [],
        "reasoning": "Human review is appropriate."
    }))
    confidence.model = "mock-model"
    confidence.allowed_confidence_levels = [
        "High",
        "Moderate",
        "Low",
        "Insufficient Evidence"
    ]
    confidence.allowed_decisions = [
        "accept_current_assessment",
        "request_more_investigation",
        "request_diagnosis_review",
        "escalate_for_human_review"
    ]
    confidence.assess(
        {
            "scenario": "simulator_only_label",
            "evidence": ["High temperature detected"]
        },
        {
            "nested": {
                "scenario_id": "simulator_only_label"
            },
            "possible_causes": ["Possible overheating"]
        }
    )

    confidence_prompt = confidence.client.models.prompts[0]
    assert "simulator_only_label" not in confidence_prompt
