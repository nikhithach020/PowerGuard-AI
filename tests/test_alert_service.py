import sqlite3

import pandas as pd
import pytest

import database.db as db
from database.alert_service import generate_alert, get_alert_history
from database.monitor_store import record_sensor_reading
from monitoring.reading_identity import (
    sensor_evidence_payload,
    stable_reading_identity,
)


@pytest.fixture
def isolated_database(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "alerts.sqlite")
    db.initialize_database()
    return tmp_path / "alerts.sqlite"


def register_reading():
    row = pd.Series({
        "reading_id": 41,
        "timestamp": "2026-12-22 10:41:00",
        "status": "Fire Hazard",
        "current": 18.5,
        "temperature": 72.0,
        "leakage_current": 0.8,
        "grounding_status": "normal",
        "shock_risk": False,
        "fire_risk": True,
        "early_warning": False,
    })
    identity = stable_reading_identity(row, "detected_hazards.csv")
    record_sensor_reading(
        identity,
        "detected_hazards.csv",
        sensor_evidence_payload(row),
    )
    return identity


def test_alert_is_linked_deduplicated_and_conflicts_are_explicit(
    isolated_database,
):
    identity = register_reading()
    report = {
        "status": "Fire Hazard",
        "orchestrator_decision": "Assessment accepted",
    }

    first = generate_alert(
        report,
        source_reading_id=identity["source_reading_id"],
    )
    repeated = generate_alert(
        report,
        source_reading_id=identity["source_reading_id"],
    )

    assert first["success"] is True
    assert first["duplicate"] is False
    assert repeated["duplicate"] is True
    assert repeated["alert_id"] == first["alert_id"]
    assert repeated["source_reading_id"] == identity["source_reading_id"]

    with pytest.raises(ValueError, match="different aggregate alert"):
        generate_alert(
            {
                "status": "Shock Hazard",
                "orchestrator_decision": "Human review required",
            },
            source_reading_id=identity["source_reading_id"],
        )

    connection = db.get_connection()
    try:
        rows = connection.execute(
            "SELECT alert_id, source_reading_id FROM alerts"
        ).fetchall()
    finally:
        connection.close()

    assert len(rows) == 1
    assert rows[0]["source_reading_id"] == identity["source_reading_id"]
    assert get_alert_history(limit=10)[0]["alert_id"] == first["alert_id"]


def test_legacy_alert_history_survives_database_migration(
    monkeypatch, tmp_path
):
    legacy_path = tmp_path / "legacy-alerts.sqlite"
    monkeypatch.setattr(db, "DB_PATH", legacy_path)
    connection = sqlite3.connect(legacy_path)
    connection.execute("""
        CREATE TABLE alerts (
            alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
            reading_id INTEGER,
            alert_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.execute(
        """
        INSERT INTO alerts (alert_type, severity, message)
        VALUES (?, ?, ?)
        """,
        ("Existing Alert", "Low", "Preserve existing history"),
    )
    connection.commit()
    connection.close()

    db.initialize_database()
    history = get_alert_history(limit=10)

    assert len(history) == 1
    assert history[0]["alert_type"] == "Existing Alert"
    assert history[0]["source_reading_id"] is None


def test_normal_reading_does_not_create_alert(isolated_database):
    result = generate_alert({
        "status": "Normal",
        "orchestrator_decision": "Assessment accepted",
    })

    assert result["success"] is False
    assert get_alert_history(limit=10) == []
