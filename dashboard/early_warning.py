import pandas as pd

from dashboard.presentation import parse_risk_flag


def summarize_early_warnings(
    readings: pd.DataFrame,
) -> tuple[pd.DataFrame, int, int]:
    if "early_warning" not in readings.columns:
        return readings.iloc[0:0].copy(), 0, 0

    early_readings = readings[
        readings["early_warning"].map(parse_risk_flag).eq(True)
    ].copy()
    trend_evidence = early_readings.get(
        "trend_evidence",
        pd.Series("", index=early_readings.index, dtype="string"),
    ).fillna("").astype(str)
    early_readings["trend_evidence"] = trend_evidence

    fire_signals = trend_evidence.str.contains(
        "Temperature and current",
        case=False,
        na=False,
    ).sum()
    shock_signals = trend_evidence.str.contains(
        "Leakage current",
        case=False,
        na=False,
    ).sum()

    return early_readings, int(fire_signals), int(shock_signals)
