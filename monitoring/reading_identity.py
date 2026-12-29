import hashlib
import json
import math
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd


NUMERIC_SENSOR_FIELDS = {
    "voltage",
    "current",
    "temperature",
    "leakage_current",
    "temperature_change",
    "current_change",
    "leakage_change"
}

BOOLEAN_SENSOR_FIELDS = {
    "shock_risk",
    "fire_risk",
    "early_warning"
}


def _json_safe(value):
    if isinstance(value, pd.Timestamp):
        return value.isoformat()

    if isinstance(value, dict):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]

    if value is None:
        return None

    if hasattr(value, "item"):
        return _json_safe(value.item())

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if pd.isna(value):
        return None

    return value


def _is_missing(value):
    if value is None:
        return True

    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _canonical_number(value):
    if _is_missing(value):
        return None

    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return str(value).strip()

    if not number.is_finite():
        return None

    result = float(number)
    if not math.isfinite(result):
        raise ValueError(f"Invalid numeric sensor value: {value}")

    return result


def _canonical_boolean(value):
    if _is_missing(value):
        return None

    if isinstance(value, bool):
        return value

    normalized = str(value).strip().lower()
    if normalized in ("true", "1", "yes", "y"):
        return True
    if normalized in ("false", "0", "no", "n"):
        return False

    return str(value).strip()


def _canonical_identifier(value):
    if _is_missing(value):
        return None

    text = str(value).strip()
    try:
        number = Decimal(text)
    except InvalidOperation:
        return text

    if not number.is_finite():
        return text
    if number == number.to_integral_value():
        return str(int(number))
    return format(number.normalize(), "f")


def _canonical_timestamp(value):
    if _is_missing(value):
        return None

    timestamp = pd.to_datetime(value, errors="coerce", utc=True)
    if pd.isna(timestamp):
        raise ValueError(f"Invalid sensor timestamp: {value}")
    return timestamp.isoformat()


def stable_reading_identity(row, source_name):
    reading_key = _canonical_identifier(row.get("reading_id"))
    timestamp = pd.to_datetime(
        row.get("timestamp"),
        errors="coerce",
        utc=True
    )

    if reading_key is None or timestamp is pd.NaT or pd.isna(timestamp):
        raise ValueError(
            "Sensor reading requires a valid reading_id and timestamp."
        )

    if not reading_key:
        raise ValueError("Sensor reading_id must not be empty.")

    timestamp_value = timestamp.isoformat()
    identity = {
        "source_name": str(source_name),
        "reading_key": reading_key,
        "timestamp": timestamp_value
    }

    encoded = json.dumps(
        identity,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")

    return {
        "source_reading_id": hashlib.sha256(encoded).hexdigest(),
        "source_reading_key": reading_key,
        "recorded_at": timestamp_value
    }


def sensor_evidence_payload(row):
    safe_row = _json_safe(row.to_dict() if hasattr(row, "to_dict") else row)
    if not isinstance(safe_row, dict):
        raise ValueError("Sensor reading must be a mapping.")

    return {
        str(key): value
        for key, value in safe_row.items()
        if str(key).lower() not in {
            "scenario",
            "scenario_label",
            "scenario_id"
        }
    }


def canonicalize_sensor_evidence(evidence):
    if not isinstance(evidence, dict):
        raise ValueError("Sensor evidence must be a mapping.")

    payload = {}
    for key, value in evidence.items():
        key_name = str(key)
        normalized_key = key_name.lower()
        if normalized_key in {
            "scenario",
            "scenario_label",
            "scenario_id"
        }:
            continue

        if normalized_key in NUMERIC_SENSOR_FIELDS:
            payload[key_name] = _canonical_number(value)
        elif normalized_key in BOOLEAN_SENSOR_FIELDS:
            payload[key_name] = _canonical_boolean(value)
        elif normalized_key == "reading_id":
            payload[key_name] = _canonical_identifier(value)
        elif normalized_key == "timestamp":
            payload[key_name] = _canonical_timestamp(value)
        else:
            payload[key_name] = value

    return payload


def file_fingerprint(path):
    digest = hashlib.sha256()

    with Path(path).open("rb") as file:
        for chunk in iter(lambda: file.read(64 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()
