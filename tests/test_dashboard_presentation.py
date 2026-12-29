import pandas as pd

from dashboard.presentation import (
    count_alerts_by_severity,
    latest_sensor_state,
    parse_risk_flag,
    readings_in_last_24_hours,
    report_for_source_reading,
)


def test_risk_flags_preserve_explicit_false_and_reject_unknown_values():
    assert parse_risk_flag(False) is False
    assert parse_risk_flag("false") is False
    assert parse_risk_flag(True) is True
    assert parse_risk_flag("") is None
    assert parse_risk_flag("not sure") is None
    assert parse_risk_flag(None) is None


def test_latest_sensor_state_does_not_call_invalid_flags_clear():
    readings = pd.DataFrame(
        [
            {
                "shock_risk": False,
                "fire_risk": False,
                "early_warning": "invalid",
            },
            {
                "shock_risk": False,
                "fire_risk": True,
                "early_warning": None,
            },
        ]
    )

    _, state = latest_sensor_state(readings)
    assert state == "hazard"

    readings.loc[1, "fire_risk"] = False
    _, state = latest_sensor_state(readings)
    assert state == "indeterminate"


def test_alert_counts_use_only_persisted_supported_severities():
    assert count_alerts_by_severity(
        [
            {"severity": "Critical"},
            {"severity": "high"},
            {"severity": "Moderate"},
            {"severity": "Unknown"},
        ]
    ) == {"Critical": 1, "High": 1, "Moderate": 1}


def test_report_lookup_returns_latest_report_for_matching_source():
    reports = [
        {"report": {"source_reading_id": "reading-1", "version": 1}},
        {"report": {"source_reading_id": "reading-2", "version": 1}},
        {"report": {"source_reading_id": "reading-1", "version": 2}},
    ]

    assert report_for_source_reading(reports, "reading-1") == {
        "source_reading_id": "reading-1",
        "version": 2,
    }
    assert report_for_source_reading(reports, "missing") is None


def test_recent_readings_are_anchored_to_latest_simulated_timestamp():
    readings = pd.DataFrame(
        {
            "timestamp": [
                "2026-12-27 11:59:59",
                "2026-12-27 12:00:00",
                "2026-12-28 11:59:59",
                "2026-12-28 12:00:00",
            ],
            "current": [0.0, 1.0, 2.0, 3.0],
        }
    )

    recent = readings_in_last_24_hours(readings)
    assert recent["current"].tolist() == [1.0, 2.0, 3.0]
