import pandas as pd

from dashboard.early_warning import summarize_early_warnings


def test_early_warning_page_handles_missing_trend_evidence_column():
    readings = pd.DataFrame([{
        "reading_id": 1,
        "early_warning": True,
    }])

    early_readings, fire_signals, shock_signals = (
        summarize_early_warnings(readings)
    )

    assert len(early_readings) == 1
    assert early_readings["trend_evidence"].tolist() == [""]
    assert fire_signals == 0
    assert shock_signals == 0


def test_early_warning_summary_counts_available_trend_evidence():
    readings = pd.DataFrame([
        {
            "reading_id": 1,
            "early_warning": True,
            "trend_evidence": "Temperature and current are increasing",
        },
        {
            "reading_id": 2,
            "early_warning": True,
            "trend_evidence": "Leakage current is increasing",
        },
        {
            "reading_id": 3,
            "early_warning": False,
            "trend_evidence": "Temperature and current are increasing",
        },
    ])

    early_readings, fire_signals, shock_signals = (
        summarize_early_warnings(readings)
    )

    assert len(early_readings) == 2
    assert fire_signals == 1
    assert shock_signals == 1


def test_early_warning_summary_does_not_treat_invalid_strings_as_true():
    readings = pd.DataFrame([
        {"reading_id": 1, "early_warning": "False"},
        {"reading_id": 2, "early_warning": "unknown"},
        {"reading_id": 3, "early_warning": "True"},
    ])

    early_readings, fire_signals, shock_signals = (
        summarize_early_warnings(readings)
    )

    assert early_readings["reading_id"].tolist() == [3]
    assert fire_signals == 0
    assert shock_signals == 0


def test_early_warning_summary_handles_a_missing_flag_column():
    readings = pd.DataFrame([{"reading_id": 1}])

    early_readings, fire_signals, shock_signals = (
        summarize_early_warnings(readings)
    )

    assert early_readings.empty
    assert fire_signals == 0
    assert shock_signals == 0
