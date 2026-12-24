from agents.investigation_agent import InvestigationAgent
from agents.diagnosis_agent import DiagnosisAgent


DATA_PATH = "data/detected_hazards.csv"


# Initialize both agents
investigation_agent = InvestigationAgent(DATA_PATH)
diagnosis_agent = DiagnosisAgent(DATA_PATH)


# Select a reading to investigate
row_index = 150


print("\n===================================")
print("       POWERGUARD AI SYSTEM")
print("===================================")


# Investigation Agent
print("\n🕵️ INVESTIGATION AGENT REPORT")

investigation_report = investigation_agent.investigate(row_index)

print("Scenario:", investigation_report["scenario"])
print("Status:", investigation_report["status"])

print("\nSupporting Evidence:")

for item in investigation_report["evidence"]:
    print("-", item)

print("\nConclusion:")
print(investigation_report["conclusion"])


# Diagnosis Agent
print("\n===================================")
print("🧠 DIAGNOSIS AGENT REPORT")
print("===================================")

diagnosis_report = diagnosis_agent.diagnose(row_index)

print("Status:", diagnosis_report["status"])

print("\nPossible Causes:")

for cause in diagnosis_report["possible_causes"]:
    print("-", cause)

print("\nSupporting Evidence:")

for item in diagnosis_report["supporting_evidence"]:
    print("-", item)

print("\nRecommendation:")
print(diagnosis_report["recommendation"])


print("\n===================================")
print("       ANALYSIS COMPLETED")
print("===================================")