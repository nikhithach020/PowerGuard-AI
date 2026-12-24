
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from database.alert_service import (
    generate_alert,
    get_alert_history
)

from database.db import get_connection


print("\n====================================")
print(" POWERGUARD AI ALERT SERVICE TEST")
print("====================================")

try:

    # Simulated workflow report
    test_report = {
        "scenario": "developing_fire",
        "status": "Fire Hazard",
        "orchestrator_decision": "Assessment accepted"
    }

    # Generate alert
    print("\nGenerating test alert...")

    result = generate_alert(test_report)

    assert result["success"] is True

    print("Alert generated successfully!")
    print("Alert ID:", result["alert_id"])
    print("Alert Type:", result["alert_type"])
    print("Severity:", result["severity"])

    # Verify alert exists in SQLite
    connection = get_connection()

    saved_alert = connection.execute(
        """
        SELECT *
        FROM alerts
        WHERE alert_id = ?
        """,
        (result["alert_id"],)
    ).fetchone()

    connection.close()

    assert saved_alert is not None

    print("\nDatabase verification: PASSED")

    # Test alert history
    history = get_alert_history()

    assert any(
        alert["alert_id"] == result["alert_id"]
        for alert in history
    )

    print("Alert history verification: PASSED")

    # Test normal status does not create an alert
    normal_report = {
        "scenario": "normal",
        "status": "Normal",
        "orchestrator_decision": "Assessment accepted"
    }

    normal_result = generate_alert(normal_report)

    assert normal_result["success"] is False

    print("Normal reading verification: PASSED")

    print("\nALL ALERT SERVICE TESTS PASSED!")

except Exception as error:

    print("\nALERT SERVICE TEST FAILED!")
    print("Error:", error)

    raise
