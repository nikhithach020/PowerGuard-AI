
import sqlite3
from pathlib import Path


# Find the main project directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Store the database inside the data folder
DATA_FOLDER = PROJECT_ROOT / "data"
DATA_FOLDER.mkdir(exist_ok=True)

DB_PATH = DATA_FOLDER / "powerguard.db"


def get_connection():

    connection = sqlite3.connect(DB_PATH)

    connection.row_factory = sqlite3.Row

    # Enable foreign key relationships
    connection.execute("PRAGMA foreign_keys = ON")

    return connection


def initialize_database():

    connection = get_connection()

    cursor = connection.cursor()

    # 1. Users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 2. Properties table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS properties (
            property_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            property_name TEXT NOT NULL,
            property_type TEXT NOT NULL,
            location TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (user_id)
            REFERENCES users(user_id)
            ON DELETE CASCADE
        )
    """)

    # 3. Monitoring devices table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS devices (
            device_id INTEGER PRIMARY KEY AUTOINCREMENT,
            property_id INTEGER NOT NULL,
            device_code TEXT NOT NULL UNIQUE,
            device_secret_hash TEXT,
            device_name TEXT NOT NULL,
            status TEXT DEFAULT 'not_connected',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (property_id)
            REFERENCES properties(property_id)
            ON DELETE CASCADE
        )
    """)

    # 4. Electrical circuits table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS circuits (
            circuit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            property_id INTEGER NOT NULL,
            circuit_code TEXT NOT NULL,
            circuit_name TEXT NOT NULL,

            FOREIGN KEY (property_id)
            REFERENCES properties(property_id)
            ON DELETE CASCADE,

            UNIQUE(property_id, circuit_code)
        )
    """)

    # 5. Electrical readings table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS readings (
            reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id INTEGER NOT NULL,
            circuit_id INTEGER,
            voltage REAL,
            current REAL,
            temperature REAL,
            leakage_current REAL,
            grounding_status TEXT,
            data_source TEXT DEFAULT 'simulated',
            recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (device_id)
            REFERENCES devices(device_id)
            ON DELETE CASCADE,

            FOREIGN KEY (circuit_id)
            REFERENCES circuits(circuit_id)
            ON DELETE SET NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sensor_readings (
            source_reading_id TEXT PRIMARY KEY,
            source_name TEXT NOT NULL,
            source_reading_key TEXT NOT NULL,
            recorded_at TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            evidence_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source_name, source_reading_key)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS approval_cases (
            case_id TEXT PRIMARY KEY,
            source_reading_id TEXT NOT NULL UNIQUE,
            owner_user_id INTEGER NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(case_id, source_reading_id),
            FOREIGN KEY (source_reading_id)
                REFERENCES sensor_readings(source_reading_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (owner_user_id)
                REFERENCES users(user_id)
                ON DELETE RESTRICT
        )
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_approval_case_update_guard
        BEFORE UPDATE ON approval_cases
        BEGIN
            SELECT RAISE(ABORT, 'Approval case identity and ownership are immutable.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_approval_case_delete_guard
        BEFORE DELETE ON approval_cases
        BEGIN
            SELECT RAISE(ABORT, 'Approval cases cannot be deleted.');
        END
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS remediation_proposals (
            proposal_id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL,
            source_reading_id TEXT NOT NULL,
            proposal_version INTEGER NOT NULL CHECK(proposal_version >= 1),
            remediation_json TEXT NOT NULL,
            risk_assessment_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN (
                'PENDING_REVIEW',
                'APPROVED_FOR_PROFESSIONAL_REVIEW',
                'REJECTED',
                'REQUIRES_REVISION'
            )),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(case_id, proposal_version),
            UNIQUE(proposal_id, case_id, source_reading_id),
            FOREIGN KEY (case_id, source_reading_id)
                REFERENCES approval_cases(case_id, source_reading_id)
                ON DELETE RESTRICT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS approval_decisions (
            decision_id TEXT PRIMARY KEY,
            proposal_id TEXT NOT NULL UNIQUE,
            case_id TEXT NOT NULL,
            source_reading_id TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN (
                'APPROVED_FOR_PROFESSIONAL_REVIEW',
                'REJECTED',
                'REQUIRES_REVISION'
            )),
            reason TEXT,
            officer_user_id INTEGER NOT NULL,
            officer_role TEXT NOT NULL CHECK(officer_role IN ('officer', 'admin')),
            decided_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK(
                decision = 'APPROVED_FOR_PROFESSIONAL_REVIEW'
                OR length(trim(coalesce(reason, ''))) > 0
            ),
            FOREIGN KEY (proposal_id, case_id, source_reading_id)
                REFERENCES remediation_proposals(
                    proposal_id, case_id, source_reading_id
                )
                ON DELETE RESTRICT,
            FOREIGN KEY (case_id, source_reading_id)
                REFERENCES approval_cases(case_id, source_reading_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (officer_user_id)
                REFERENCES users(user_id)
                ON DELETE RESTRICT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS approval_audit_history (
            audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT NOT NULL UNIQUE,
            event_type TEXT NOT NULL CHECK(event_type IN (
                'PROPOSAL_DECIDED'
            )),
            proposal_id TEXT NOT NULL,
            case_id TEXT NOT NULL,
            source_reading_id TEXT NOT NULL,
            proposal_version INTEGER NOT NULL,
            actor_user_id INTEGER NOT NULL,
            actor_role TEXT NOT NULL CHECK(actor_role IN ('officer', 'admin')),
            decision TEXT NOT NULL CHECK(decision IN (
                'APPROVED_FOR_PROFESSIONAL_REVIEW',
                'REJECTED',
                'REQUIRES_REVISION'
            )),
            reason TEXT,
            occurred_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (proposal_id, case_id, source_reading_id)
                REFERENCES remediation_proposals(
                    proposal_id, case_id, source_reading_id
                )
                ON DELETE RESTRICT,
            FOREIGN KEY (case_id, source_reading_id)
                REFERENCES approval_cases(case_id, source_reading_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (actor_user_id)
                REFERENCES users(user_id)
                ON DELETE RESTRICT
        )
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_proposal_insert_pending
        BEFORE INSERT ON remediation_proposals
        WHEN NEW.status != 'PENDING_REVIEW'
        BEGIN
            SELECT RAISE(ABORT, 'New proposals must be pending review.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_proposal_version_sequence
        BEFORE INSERT ON remediation_proposals
        WHEN
            (
                NEW.proposal_version = 1
                AND EXISTS (
                    SELECT 1 FROM remediation_proposals
                    WHERE case_id = NEW.case_id
                )
            )
            OR
            (
                NEW.proposal_version > 1
                AND NOT EXISTS (
                    SELECT 1 FROM remediation_proposals
                    WHERE case_id = NEW.case_id
                      AND proposal_version = NEW.proposal_version - 1
                      AND status = 'REQUIRES_REVISION'
                )
            )
        BEGIN
            SELECT RAISE(ABORT, 'Proposal version does not follow a revision request.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_proposal_update_guard
        BEFORE UPDATE ON remediation_proposals
        WHEN NOT (
            OLD.status = 'PENDING_REVIEW'
            AND NEW.status IN (
                'APPROVED_FOR_PROFESSIONAL_REVIEW',
                'REJECTED',
                'REQUIRES_REVISION'
            )
            AND NEW.proposal_id IS OLD.proposal_id
            AND NEW.case_id IS OLD.case_id
            AND NEW.source_reading_id IS OLD.source_reading_id
            AND NEW.proposal_version IS OLD.proposal_version
            AND NEW.remediation_json IS OLD.remediation_json
            AND NEW.risk_assessment_json IS OLD.risk_assessment_json
            AND NEW.created_at IS OLD.created_at
            AND EXISTS (
                SELECT 1
                FROM approval_decisions
                WHERE proposal_id = OLD.proposal_id
                  AND decision = NEW.status
            )
        )
        BEGIN
            SELECT RAISE(ABORT, 'Proposal content is immutable.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_decision_insert_guard
        BEFORE INSERT ON approval_decisions
        WHEN
            NOT EXISTS (
                SELECT 1
                FROM remediation_proposals
                WHERE proposal_id = NEW.proposal_id
                  AND case_id = NEW.case_id
                  AND source_reading_id = NEW.source_reading_id
                  AND status = 'PENDING_REVIEW'
            )
            OR NOT EXISTS (
                SELECT 1
                FROM users
                WHERE user_id = NEW.officer_user_id
                  AND lower(trim(role)) = NEW.officer_role
                  AND lower(trim(role)) IN ('officer', 'admin')
            )
        BEGIN
            SELECT RAISE(ABORT, 'Decision actor or proposal is not authorized.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_decision_audit_insert
        AFTER INSERT ON approval_decisions
        BEGIN
            INSERT INTO approval_audit_history (
                event_id, event_type, proposal_id, case_id,
                source_reading_id, proposal_version, actor_user_id,
                actor_role, decision, reason
            )
            SELECT
                lower(hex(randomblob(16))),
                'PROPOSAL_DECIDED',
                NEW.proposal_id,
                NEW.case_id,
                NEW.source_reading_id,
                proposal_version,
                NEW.officer_user_id,
                NEW.officer_role,
                NEW.decision,
                NEW.reason
            FROM remediation_proposals
            WHERE proposal_id = NEW.proposal_id
              AND case_id = NEW.case_id
              AND source_reading_id = NEW.source_reading_id;
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_proposal_delete_guard
        BEFORE DELETE ON remediation_proposals
        BEGIN
            SELECT RAISE(ABORT, 'Proposal records cannot be deleted.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_decision_update_guard
        BEFORE UPDATE ON approval_decisions
        BEGIN
            SELECT RAISE(ABORT, 'Approval decisions are append-only.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_decision_delete_guard
        BEFORE DELETE ON approval_decisions
        BEGIN
            SELECT RAISE(ABORT, 'Approval decisions cannot be deleted.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_audit_update_guard
        BEFORE UPDATE ON approval_audit_history
        BEGIN
            SELECT RAISE(ABORT, 'Audit history is append-only.');
        END
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_audit_delete_guard
        BEFORE DELETE ON approval_audit_history
        BEGIN
            SELECT RAISE(ABORT, 'Audit history cannot be deleted.');
        END
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_approval_pending
        ON remediation_proposals(status, created_at)
    """)

    # 6. Alerts table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
            reading_id INTEGER,
            alert_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (reading_id)
            REFERENCES readings(reading_id)
            ON DELETE SET NULL
        )
    """)

    alert_columns = {
        row["name"]
        for row in cursor.execute(
            "PRAGMA table_info(alerts)"
        ).fetchall()
    }

    if "source_reading_id" not in alert_columns:
        cursor.execute("""
            ALTER TABLE alerts
            ADD COLUMN source_reading_id TEXT
            REFERENCES sensor_readings(source_reading_id)
            ON DELETE SET NULL
        """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS monitor_checkpoints (
            source_name TEXT PRIMARY KEY,
            file_fingerprint TEXT NOT NULL,
            next_row_index INTEGER NOT NULL CHECK(next_row_index >= 0),
            checkpoint_version INTEGER NOT NULL DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    checkpoint_columns = {
        row["name"]
        for row in cursor.execute(
            "PRAGMA table_info(monitor_checkpoints)"
        ).fetchall()
    }

    if "checkpoint_version" not in checkpoint_columns:
        cursor.execute(
            """
            ALTER TABLE monitor_checkpoints
            ADD COLUMN checkpoint_version INTEGER NOT NULL DEFAULT 0
            """
        )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS monitor_events (
            source_reading_id TEXT PRIMARY KEY,
            row_index INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(
                status IN ('processing', 'processed', 'failed', 'rejected')
            ),
            worker_pid INTEGER,
            worker_id TEXT,
            lease_until REAL,
            error TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (source_reading_id)
                REFERENCES sensor_readings(source_reading_id)
                ON DELETE CASCADE
        )
    """)

    monitor_event_columns = {
        row["name"]
        for row in cursor.execute(
            "PRAGMA table_info(monitor_events)"
        ).fetchall()
    }

    if "worker_id" not in monitor_event_columns:
        cursor.execute(
            "ALTER TABLE monitor_events ADD COLUMN worker_id TEXT"
        )

    if "lease_until" not in monitor_event_columns:
        cursor.execute(
            "ALTER TABLE monitor_events ADD COLUMN lease_until REAL"
        )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS workflow_stages (
            source_reading_id TEXT NOT NULL,
            stage_key TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (source_reading_id, stage_key),
            FOREIGN KEY (source_reading_id)
                REFERENCES sensor_readings(source_reading_id)
                ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS monitor_reports (
            processing_key TEXT PRIMARY KEY,
            report_json TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Useful database indexes
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_properties_user
        ON properties(user_id)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_devices_property
        ON devices(property_id)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_readings_device
        ON readings(device_id)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_alerts_reading
        ON alerts(reading_id)
    """)

    # Monitoring emits one aggregate alert per immutable sensor reading.
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_source_reading
        ON alerts(source_reading_id)
        WHERE source_reading_id IS NOT NULL
    """)

    connection.commit()
    connection.close()

    print("====================================")
    print("       POWERGUARD AI DATABASE")
    print("====================================")
    print("Database initialized successfully!")
    print(f"Database location: {DB_PATH}")
    print("Tables created:")
    print("- Users")
    print("- Properties")
    print("- Devices")
    print("- Circuits")
    print("- Readings")
    print("- Alerts")
    print("====================================")


if __name__ == "__main__":

    initialize_database()
