
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agents.investigation_agent import InvestigationAgent

DATA_PATH = PROJECT_ROOT / "data" / "detected_hazards.csv"

print("\n====================================")
print(" POWERGUARD AI INVESTIGATION TEST")
print("====================================")

try:

    agent = InvestigationAgent(DATA_PATH)

    # Find a reading with a detected hazard
    hazard_rows = agent.df[
        (agent.df["shock_risk"] == True) |
        (agent.df["fire_risk"] == True)
    ]

    if hazard_rows.empty:
        print("No hazard readings found.")
        raise SystemExit(1)

    # Get the first abnormal reading's original index
    row_index = int(hazard_rows.index[0])

    print("\nTesting reading:", row_index)

    report = agent.investigate(row_index)

    print("\nSCENARIO:")
    print(report["scenario"])

    print("\nSTATUS:")
    print(report["status"])

    print("\nPYTHON-DETECTED EVIDENCE:")
    for item in report["evidence"]:
        print("-", item)

    print("\nGEMINI STATUS:")
    print(report["ai_status"])

    print("\nGEMINI INVESTIGATION:")
    print(report["gemini_analysis"])

    if report["ai_status"] == "Success":
        print("\nTEST PASSED: Gemini investigation completed!")
    else:
        print("\nTEST INCOMPLETE: Check the Gemini error.")

except Exception as error:

    print("\nTEST FAILED!")
    print("Error:", error)

print("\n====================================")
