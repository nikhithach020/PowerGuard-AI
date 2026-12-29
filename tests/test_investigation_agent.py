import pandas as pd
import pytest

from agents.investigation_agent import InvestigationAgent


class FakeModels:
    def __init__(self, response_text="Investigation complete"):
        self.response_text = response_text
        self.prompts = []

    def generate_content(self, model, contents):
        self.prompts.append(contents)
        return type("Response", (), {"text": self.response_text})()


class FakeClient:
    def __init__(self, response_text="Investigation complete"):
        self.models = FakeModels(response_text)


def make_dataset(path, **updates):
    row = {
        "reading_id": 41,
        "timestamp": "2026-12-22 10:41:00",
        "scenario": "simulator-label-should-not-leak",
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
    }
    row.update(updates)
    pd.DataFrame([row]).to_csv(path, index=False)
    return str(path)


def make_agent(path, response_text="Investigation complete"):
    agent = InvestigationAgent.__new__(InvestigationAgent)
    agent.data_path = path
    agent.df = pd.read_csv(path)
    agent.client = FakeClient(response_text)
    agent.model = "mock-model"
    return agent


def test_investigation_passes_sensor_evidence_and_excludes_scenario(tmp_path):
    path = make_dataset(tmp_path / "readings.csv")
    agent = make_agent(path)

    report = agent.investigate(
        0,
        previous_report={"scenario": "simulator-label-should-not-leak"},
    )

    assert report["ai_status"] == "Success"
    assert report["scenario"] == "simulator-label-should-not-leak"
    assert report["sensor_evidence"]["current"] == 18.5
    assert "scenario" not in report["sensor_evidence"]
    assert "18.5" in agent.client.models.prompts[0]
    assert (
        "simulator-label-should-not-leak"
        not in agent.client.models.prompts[0]
    )


@pytest.mark.parametrize(
    "column,value",
    [
        ("shock_risk", ""),
        ("fire_risk", "not-a-boolean"),
        ("early_warning", None),
    ],
)
def test_malformed_sensor_risk_is_rejected_before_gemini(
    tmp_path, column, value
):
    path = make_dataset(tmp_path / f"readings-{column}.csv", **{column: value})
    agent = make_agent(path)

    with pytest.raises(ValueError):
        agent.investigate(0)

    assert agent.client.models.prompts == []


def test_follow_up_prompt_also_excludes_scenario_metadata(tmp_path):
    path = make_dataset(tmp_path / "follow-up.csv")
    agent = make_agent(path)

    report = agent.investigate(
        0,
        follow_up_question="Recheck the observed trend.",
        previous_report={"scenario_label": "simulator-label-should-not-leak"},
    )

    assert report["investigation_type"] == "Follow-up investigation"
    assert (
        "simulator-label-should-not-leak"
        not in agent.client.models.prompts[0]
    )
