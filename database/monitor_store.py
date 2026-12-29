import hashlib
import json
import time

from database.db import get_connection
from monitoring.reading_identity import canonicalize_sensor_evidence


def _json_text(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=str
    )


def record_sensor_reading(identity, source_name, evidence):
    canonical_evidence = canonicalize_sensor_evidence(evidence)
    evidence_json = _json_text(canonical_evidence)
    evidence_hash = hashlib.sha256(
        evidence_json.encode("utf-8")
    ).hexdigest()

    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            """
            SELECT source_reading_id, evidence_hash
            FROM sensor_readings
            WHERE source_reading_id = ?
               OR (source_name = ? AND source_reading_key = ?)
            """,
            (
                identity["source_reading_id"],
                source_name,
                identity["source_reading_key"]
            )
        ).fetchone()

        if existing:
            if (
                existing["source_reading_id"]
                != identity["source_reading_id"]
                or existing["evidence_hash"] != evidence_hash
            ):
                raise ValueError(
                    "Sensor reading identity was reused with different evidence."
                )

            connection.commit()
            return False

        connection.execute(
            """
            INSERT INTO sensor_readings
            (
                source_reading_id,
                source_name,
                source_reading_key,
                recorded_at,
                evidence_json,
                evidence_hash
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                identity["source_reading_id"],
                source_name,
                identity["source_reading_key"],
                identity["recorded_at"],
                evidence_json,
                evidence_hash
            )
        )
        connection.commit()
        return True
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_checkpoint(source_name, file_fingerprint):
    connection = get_connection()

    try:
        checkpoint = connection.execute(
            """
            SELECT file_fingerprint, next_row_index, checkpoint_version
            FROM monitor_checkpoints
            WHERE source_name = ?
            """,
            (source_name,)
        ).fetchone()

        if (
            checkpoint
            and checkpoint["file_fingerprint"] == file_fingerprint
            and checkpoint["checkpoint_version"] >= 1
        ):
            return int(checkpoint["next_row_index"])

        connection.execute(
            """
            INSERT INTO monitor_checkpoints
                (
                    source_name,
                    file_fingerprint,
                    next_row_index,
                    checkpoint_version
                )
            VALUES (?, ?, 0, 1)
            ON CONFLICT(source_name) DO UPDATE SET
                file_fingerprint = excluded.file_fingerprint,
                next_row_index = 0,
                checkpoint_version = 1,
                updated_at = CURRENT_TIMESTAMP
            """,
            (source_name, file_fingerprint)
        )
        connection.commit()
        return 0
    finally:
        connection.close()


def save_checkpoint(source_name, file_fingerprint, next_row_index):
    if not isinstance(next_row_index, int) or next_row_index < 0:
        raise ValueError("Checkpoint row index must be non-negative.")

    connection = get_connection()

    try:
        connection.execute(
            """
            INSERT INTO monitor_checkpoints
                (
                    source_name,
                    file_fingerprint,
                    next_row_index,
                    checkpoint_version
                )
            VALUES (?, ?, ?, 1)
            ON CONFLICT(source_name) DO UPDATE SET
                file_fingerprint = excluded.file_fingerprint,
                next_row_index = CASE
                    WHEN monitor_checkpoints.file_fingerprint =
                        excluded.file_fingerprint
                    THEN MAX(
                        monitor_checkpoints.next_row_index,
                        excluded.next_row_index
                    )
                    ELSE excluded.next_row_index
                END,
                checkpoint_version = 1,
                updated_at = CURRENT_TIMESTAMP
            """,
            (source_name, file_fingerprint, next_row_index)
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def claim_event(
    source_reading_id,
    row_index,
    worker_id,
    lease_seconds=45
):
    if not isinstance(worker_id, str) or not worker_id.strip():
        raise ValueError("A process-instance worker ID is required.")
    if not isinstance(lease_seconds, (int, float)) or lease_seconds <= 0:
        raise ValueError("Event lease duration must be positive.")

    now = time.time()
    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")
        event = connection.execute(
            """
            SELECT status, lease_until
            FROM monitor_events
            WHERE source_reading_id = ?
            """,
            (source_reading_id,)
        ).fetchone()

        if event and event["status"] in ("processed", "rejected"):
            connection.commit()
            return "duplicate"

        if (
            event
            and event["status"] == "processing"
            and event["lease_until"] is not None
            and float(event["lease_until"]) > now
        ):
            connection.commit()
            return "busy"

        connection.execute(
            """
            INSERT INTO monitor_events
                (
                    source_reading_id,
                    row_index,
                    status,
                    worker_id,
                    lease_until,
                    error
                )
            VALUES (?, ?, 'processing', ?, ?, NULL)
            ON CONFLICT(source_reading_id) DO UPDATE SET
                row_index = excluded.row_index,
                status = 'processing',
                worker_id = excluded.worker_id,
                lease_until = excluded.lease_until,
                error = NULL,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                source_reading_id,
                row_index,
                worker_id,
                now + lease_seconds
            )
        )
        connection.commit()
        return "claimed"
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def heartbeat_event(source_reading_id, worker_id, lease_seconds=45):
    if not isinstance(lease_seconds, (int, float)) or lease_seconds <= 0:
        raise ValueError("Event lease duration must be positive.")

    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            UPDATE monitor_events
            SET lease_until = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE source_reading_id = ?
              AND status = 'processing'
              AND worker_id = ?
            """,
            (time.time() + lease_seconds, source_reading_id, worker_id)
        )
        connection.commit()
        return cursor.rowcount == 1
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def finish_event(source_reading_id, worker_id, status, error=None):
    if status not in ("processed", "failed", "rejected"):
        raise ValueError("Invalid monitor event status.")

    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            UPDATE monitor_events
            SET status = ?,
                worker_id = NULL,
                lease_until = NULL,
                error = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE source_reading_id = ?
              AND status = 'processing'
              AND worker_id = ?
            """,
            (status, error, source_reading_id, worker_id)
        )

        if cursor.rowcount != 1:
            raise ValueError(
                "Monitor event is no longer owned by this process instance."
            )

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_workflow_stage(source_reading_id, stage_key):
    connection = get_connection()

    try:
        row = connection.execute(
            """
            SELECT result_json
            FROM workflow_stages
            WHERE source_reading_id = ? AND stage_key = ?
            """,
            (source_reading_id, stage_key)
        ).fetchone()
        return json.loads(row["result_json"]) if row else None
    finally:
        connection.close()


def save_workflow_stage(source_reading_id, stage_key, result):
    result_json = _json_text(result)
    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            INSERT OR IGNORE INTO workflow_stages
                (source_reading_id, stage_key, result_json)
            VALUES (?, ?, ?)
            """,
            (source_reading_id, stage_key, result_json)
        )
        saved = connection.execute(
            """
            SELECT result_json
            FROM workflow_stages
            WHERE source_reading_id = ? AND stage_key = ?
            """,
            (source_reading_id, stage_key)
        ).fetchone()
        connection.commit()
        return json.loads(saved["result_json"])
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def persist_report_record(processing_key, record, write_callback=None):
    if not isinstance(processing_key, str) or not processing_key.strip():
        raise ValueError("A report processing key is required.")

    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            INSERT OR IGNORE INTO monitor_reports
                (processing_key, report_json)
            VALUES (?, ?)
            """,
            (processing_key, _json_text(record))
        )
        saved = connection.execute(
            """
            SELECT report_json
            FROM monitor_reports
            WHERE processing_key = ?
            """,
            (processing_key,)
        ).fetchone()
        saved_record = json.loads(saved["report_json"])
        if write_callback is not None:
            write_callback(saved_record)
        connection.commit()
        return saved_record
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
