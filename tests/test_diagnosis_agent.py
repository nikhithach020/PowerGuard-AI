
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agents.diagnosis_agent import DiagnosisAgent

DATA_PATH = PROJECT_ROOT / "data" / "detected_hazards.csv"

print("\n====================================")
print(" POWERGUARD AI DIAGNOSIS TEST")
print("====================================")

try:

    agent = DiagnosisAgent(DATA_PATH)

    # Find a reading with a detected hazard
    hazard_rows = agent.df[
        (agent.df["shock_risk"] == True) |
        (agent.df["fire_risk"] == True)
    ]

    if hazard_rows.empty:
        print("No hazard readings found.")
        raise SystemExit(1)

    row_index = int(hazard_rows.index[0])

    print("\nTesting reading:", row_index)

    report = agent.diagnose(row_index)

    print("\nSTATUS:")
    print(report["status"])

    print("\nPYTHON-PREDICTED ROOT CAUSES:")

    for cause in report["possible_causes"]:
        print("-", cause)

    print("\nSUPPORTING EVIDENCE:")

    for item in report["supporting_evidence"]:
        print("-", item)

    print("\nGEMINI STATUS:")
    print(report["ai_status"])

    print("\nGEMINI DIAGNOSIS:")
    print(report["gemini_diagnosis"])

    print("\nRECOMMENDATION:")
    print(report["recommendation"])

    if report["ai_status"] == "Success":
        print("\nTEST PASSED: Diagnosis completed!")
    else:
        print("\nTEST INCOMPLETE: Check the Gemini error.")

except Exception as error:

    print("\nTEST FAILED!")
    print("Error:", error)

print("\n====================================")
