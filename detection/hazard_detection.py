
import pandas as pd

# ==========================================
# POWERGUARD AI
# TREND-BASED HAZARD DETECTION
# ==========================================

# Load electrical sensor data
df = pd.read_csv("data/electrical_readings.csv")

# Make sure readings are in chronological order
df["timestamp"] = pd.to_datetime(df["timestamp"])

df = df.sort_values("timestamp").reset_index(drop=True)


# ==========================================
# STEP 1: ANALYSE ELECTRICAL TRENDS
# ==========================================

# Compare each reading with the reading
# from 10 minutes earlier.

WINDOW = 10

df["temperature_change"] = (
    df["temperature"] - df["temperature"].shift(WINDOW)
)

df["current_change"] = (
    df["current"] - df["current"].shift(WINDOW)
)

df["leakage_change"] = (
    df["leakage_current"] -
    df["leakage_current"].shift(WINDOW)
)


# ==========================================
# STEP 2: DETECT HAZARDS
# ==========================================

def detect_hazards(row):

    shock_risk = False
    fire_risk = False

    early_warning = False

    findings = []
    trend_evidence = []

    # --------------------------------------
    # SHOCK HAZARD DETECTION
    # --------------------------------------

    if row["leakage_current"] > 10:

        shock_risk = True
        findings.append("High leakage current")

    if row["grounding_status"] == "abnormal":

        shock_risk = True
        findings.append("Abnormal grounding")

    # --------------------------------------
    # FIRE HAZARD DETECTION
    # --------------------------------------

    if row["current"] > 15:

        fire_risk = True
        findings.append("High current")

    if row["temperature"] > 60:

        fire_risk = True
        findings.append("High temperature")

    # --------------------------------------
    # DEVELOPING FIRE WARNING
    # --------------------------------------

    if pd.notna(row["temperature_change"]):

        if (
            row["temperature_change"] >= 4
            and row["current_change"] >= 1
        ):

            early_warning = True

            trend_evidence.append(
                "Temperature and current are increasing together"
            )

    # --------------------------------------
    # DEVELOPING SHOCK WARNING
    # --------------------------------------

    if pd.notna(row["leakage_change"]):

        if row["leakage_change"] >= 2:

            early_warning = True

            trend_evidence.append(
                "Leakage current is increasing over time"
            )

    # --------------------------------------
    # COMBINE HAZARD RESULTS
    # --------------------------------------

    if shock_risk and fire_risk:

        status = "Combined Hazard"

    elif shock_risk:

        status = "Shock Hazard"

    elif fire_risk:

        status = "Fire Hazard"

    else:

        status = "Normal"

    # --------------------------------------
    # WARNING CLASSIFICATION
    # --------------------------------------

    if shock_risk and fire_risk:

        warning_type = "Combined Hazard"

    elif shock_risk:

        warning_type = "Shock Hazard"

    elif fire_risk:

        warning_type = "Fire Hazard"

    elif early_warning:

        warning_type = "Developing Hazard"

    else:

        warning_type = "No Warning"

    # --------------------------------------
    # PREPARE DETECTION REPORT
    # --------------------------------------

    return pd.Series({

        "shock_risk": shock_risk,

        "fire_risk": fire_risk,

        "status": status,

        "findings": (
            ", ".join(findings)
            if findings
            else "No abnormality detected"
        ),

        "early_warning": early_warning,

        "warning_type": warning_type,

        "trend_evidence": (
            ", ".join(trend_evidence)
            if trend_evidence
            else "No developing trend detected"
        )

    })


# ==========================================
# STEP 3: APPLY DETECTION TO ALL READINGS
# ==========================================

results = df.apply(
    detect_hazards,
    axis=1
)

df = pd.concat(
    [df, results],
    axis=1
)


# ==========================================
# STEP 4: SAVE DETECTION RESULTS
# ==========================================

df.to_csv(
    "data/detected_hazards.csv",
    index=False
)


# ==========================================
# STEP 5: DISPLAY SUMMARY
# ==========================================

print("\n====================================")
print(" POWERGUARD AI - HAZARD DETECTION")
print("====================================")

print("\nTotal readings:", len(df))

print("\nHazard summary:")
print(df["status"].value_counts())

print("\nEarly warning summary:")
print(df["early_warning"].value_counts())

print("\nWarning type summary:")
print(df["warning_type"].value_counts())

print("\nSample developing warnings:")

developing = df[
    df["early_warning"] == True
]

print(
    developing[
        [
            "reading_id",
            "timestamp",
            "temperature",
            "current",
            "leakage_current",
            "warning_type",
            "trend_evidence"
        ]
    ].head(10)
)

print("\nDetection results saved to:")
print("data/detected_hazards.csv")

print("\nHazard detection completed successfully!")
