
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
