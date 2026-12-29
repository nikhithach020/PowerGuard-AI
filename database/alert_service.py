
from database.db import get_connection


def generate_alert(
    final_report,
    reading_id=None,
    source_reading_id=None
):
    """Persist one aggregate alert for a stable sensor-reading identity."""

    if not isinstance(final_report, dict):
        raise ValueError("Invalid workflow report.")

    status = str(
        final_report.get("status", "")
    ).strip().lower()

    workflow_decision = str(
        final_report.get("orchestrator_decision", "")
    )

    investigation = final_report.get("investigation", {})
    diagnosis = final_report.get("diagnosis", {})

    if not isinstance(investigation, dict):
        investigation = {}

    if not isinstance(diagnosis, dict):
        diagnosis = {}

    investigation_evidence = investigation.get("evidence", [])
    diagnosis_evidence = diagnosis.get("supporting_evidence", [])
    possible_causes = diagnosis.get("possible_causes", [])

    investigation_trends = investigation.get("trend_evidence", {})
    diagnosis_trends = diagnosis.get("trend_evidence", {})

    if not isinstance(investigation_evidence, list):
        investigation_evidence = []

    if not isinstance(diagnosis_evidence, list):
        diagnosis_evidence = []

    if not isinstance(possible_causes, list):
        possible_causes = []

    if not isinstance(investigation_trends, dict):
        investigation_trends = {}

    if not isinstance(diagnosis_trends, dict):
        diagnosis_trends = {}

    all_evidence = (
        investigation_evidence
        + diagnosis_evidence
        + possible_causes
    )

    evidence_text = " ".join(
        str(item).lower()
        for item in all_evidence
    )

    trend_data = {
        **investigation_trends,
        **diagnosis_trends
    }

    temperature_change = float(
        trend_data.get("temperature_change", 0) or 0
    )

    current_change = float(
        trend_data.get("current_change", 0) or 0
    )

    leakage_change = float(
        trend_data.get("leakage_change", 0) or 0
    )

    developing_risk = (
        temperature_change >= 4
        or current_change >= 1
        or leakage_change >= 2
        or "early-warning indicator" in evidence_text
        or "developing hazard" in evidence_text
        or "developing risk" in evidence_text
    )

    alert_type = None
    severity = None

    if "combined" in status and "hazard" in status:

        alert_type = "Combined Electrical Hazard"
        severity = "Critical"

    elif "fire" in status and "hazard" in status:

        alert_type = "Fire Hazard"
        severity = "High"

    elif "shock" in status and "hazard" in status:

        alert_type = "Electric Shock Hazard"
        severity = "Critical"

    elif "hazard" in status:

        alert_type = "Electrical Hazard"
        severity = "High"

    elif developing_risk and all_evidence:

        alert_type = "Developing Electrical Risk"
        severity = "Moderate"

    else:

        return {
            "success": False,
            "message": (
                "No supported hazard or developing-risk "
                "evidence found. Alert not generated."
            )
        }

    if severity == "Moderate":

        message = (
            "PowerGuard AI detected developing electrical "
            "risk indicators from sensor trends. "
            "This is an early warning, not a confirmed fault. "
        )

    else:

        message = (
            f"PowerGuard AI detected a potential {alert_type}. "
        )

    message += (
        f"Sensor status: {status}. "
        f"Workflow decision: {workflow_decision}. "
        "Measurements are simulated and require qualified "
        "electrical inspection."
    )

    connection = get_connection()

    try:
        if source_reading_id is not None:
            if (
                not isinstance(source_reading_id, str)
                or not source_reading_id.strip()
            ):
                raise ValueError("Invalid source reading identifier.")

            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                """
                SELECT alert_id, alert_type, severity, message
                FROM alerts
                WHERE source_reading_id = ?
                """,
                (source_reading_id,)
            ).fetchone()

            if existing:
                if existing["alert_type"] != alert_type:
                    raise ValueError(
                        "A different aggregate alert already exists for "
                        f"source reading {source_reading_id}: "
                        f"{existing['alert_type']} != {alert_type}."
                    )

                return {
                    "success": True,
                    "alert_id": existing["alert_id"],
                    "alert_type": existing["alert_type"],
                    "severity": existing["severity"],
                    "message": existing["message"],
                    "source_reading_id": source_reading_id,
                    "duplicate": True
                }

        if source_reading_id is None:
            cursor = connection.execute(
                """
                INSERT INTO alerts
                (
                    reading_id,
                    alert_type,
                    severity,
                    message
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    reading_id,
                    alert_type,
                    severity,
                    message
                )
            )
        else:
            cursor = connection.execute(
                """
                INSERT INTO alerts
                (
                    reading_id,
                    alert_type,
                    severity,
                    message,
                    source_reading_id
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    reading_id,
                    alert_type,
                    severity,
                    message,
                    source_reading_id
                )
            )

        connection.commit()

        return {
            "success": True,
            "alert_id": cursor.lastrowid,
            "alert_type": alert_type,
            "severity": severity,
            "message": message,
            "source_reading_id": source_reading_id,
            "duplicate": False
        }

    except Exception:

        connection.rollback()
        raise

    finally:

        connection.close()


def get_alert_history(limit=50):

    if not isinstance(limit, int) or limit <= 0:
        raise ValueError(
            "Limit must be a positive integer."
        )

    connection = get_connection()

    try:
        alert_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(alerts)"
            ).fetchall()
        }
        source_reading_column = (
            "source_reading_id"
            if "source_reading_id" in alert_columns
            else "NULL AS source_reading_id"
        )

        alerts = connection.execute(
            f"""
            SELECT
                alert_id,
                reading_id,
                {source_reading_column},
                alert_type,
                severity,
                message,
                created_at
            FROM alerts
            ORDER BY alert_id DESC
            LIMIT ?
            """,
            (limit,)
        ).fetchall()

        return [
            dict(alert)
            for alert in alerts
        ]

    finally:

        connection.close()
