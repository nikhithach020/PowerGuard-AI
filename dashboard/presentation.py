from __future__ import annotations

from numbers import Real
from typing import Any

import pandas as pd


RISK_FLAG_FIELDS = ("shock_risk", "fire_risk", "early_warning")
ALERT_SEVERITIES = ("Critical", "High", "Moderate")


def parse_risk_flag(value: Any) -> bool | None:
    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        return None

    if isinstance(value, bool):
        return value

    if isinstance(value, Real):
        if value in (0, 1):
            return bool(value)
        return None

    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n"}:
        return False
    return None


def latest_sensor_state(
    readings: pd.DataFrame,
) -> tuple[pd.Series | None, str]:
    if readings.empty:
        return None, "unavailable"

    row = readings.iloc[-1]
    flags = [parse_risk_flag(row.get(field)) for field in RISK_FLAG_FIELDS]
    if any(flag is True for flag in flags):
        return row, "hazard"
    if any(flag is None for flag in flags):
        return row, "indeterminate"
    return row, "clear"


def count_alerts_by_severity(alerts: list[dict[str, Any]]) -> dict[str, int]:
    counts = {severity: 0 for severity in ALERT_SEVERITIES}
    for alert in alerts:
        if not isinstance(alert, dict):
            continue
        severity = str(alert.get("severity", "")).strip().casefold()
        for expected in ALERT_SEVERITIES:
            if severity == expected.casefold():
                counts[expected] += 1
                break
    return counts


def report_for_source_reading(
    reports: list[dict[str, Any]],
    source_reading_id: str | None,
) -> dict[str, Any] | None:
    if not source_reading_id:
        return None

    for record in reversed(reports):
        if not isinstance(record, dict):
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            continue
        report_source_id = report.get("source_reading_id")
        if not report_source_id:
            investigation = report.get("investigation")
            if isinstance(investigation, dict):
                report_source_id = investigation.get("source_reading_id")
        if report_source_id == source_reading_id:
            return report
    return None


def readings_in_last_24_hours(readings: pd.DataFrame) -> pd.DataFrame:
    if readings.empty or "timestamp" not in readings.columns:
        return readings.iloc[0:0].copy()

    timestamps = pd.to_datetime(readings["timestamp"], errors="coerce", utc=True)
    valid_timestamps = timestamps.dropna()
    if valid_timestamps.empty:
        return readings.iloc[0:0].copy()

    cutoff = valid_timestamps.max() - pd.Timedelta(hours=24)
    return readings.loc[timestamps >= cutoff].copy()
