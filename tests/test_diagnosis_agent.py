import pandas as pd

from agents.diagnosis_agent import DiagnosisAgent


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
        "scenario": "diagnosis-scenario-label",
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
        "trend_evidence": "Temperature and current are increasing together",
    }]).to_csv(path, index=False)
    return str(path)


def make_agent(path, response_text):
    agent = DiagnosisAgent.__new__(DiagnosisAgent)
    agent.data_path = path
    agent.df = pd.read_csv(path)
    agent.client = FakeClient(response_text)
    agent.model = "mock-model"
    return agent


def test_diagnosis_receives_investigation_evidence_without_scenario(tmp_path):
    path = make_dataset(tmp_path / "readings.csv")
    agent = make_agent(path, "Possible overheating; inspection needed")

    report = agent.diagnose(
        0,
        investigation_report={
            "scenario": "diagnosis-scenario-label",
            "evidence": ["High temperature detected"],
        },
        previous_report={
            "nested": {"scenario_label": "diagnosis-scenario-label"},
        },
    )

    prompt = agent.client.models.prompts[0]
    assert report["ai_status"] == "Success"
    assert "High temperature detected" in prompt
    assert "diagnosis-scenario-label" not in prompt
    assert report["possible_causes"]
    assert all(
        cause.lower().startswith("possible ")
        for cause in report["possible_causes"]
    )


def test_empty_gemini_response_is_reported_as_failed_without_losing_evidence(
    tmp_path,
):
    path = make_dataset(tmp_path / "empty-response.csv")
    agent = make_agent(path, "")

    report = agent.diagnose(0)

    assert report["ai_status"] == "Failed"
    assert report["supporting_evidence"]
    assert "Possible" in report["recommendation"] or (
        "qualified electrician" in report["recommendation"].lower()
    )
