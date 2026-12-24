
import pandas as pd
import random
from datetime import datetime, timedelta

# ==========================================
# POWERGUARD AI
# CONTINUOUS ELECTRICAL READINGS SIMULATOR
# ==========================================

random.seed(42)

readings = []

HOUSE_ID = "HOME001"
METER_ID = "METER001"
CIRCUIT_ID = "MAIN001"

start_time = datetime(2026, 12, 22, 10, 0, 0)

reading_number = 1


def add_reading(
    scenario,
    current,
    temperature,
    leakage_current,
    grounding_status="normal"
):
    global reading_number

    voltage = random.uniform(220, 240)

    timestamp = start_time + timedelta(
        minutes=reading_number - 1
    )

    readings.append({
        "reading_id": reading_number,
        "timestamp": timestamp,
        "house_id": HOUSE_ID,
        "meter_id": METER_ID,
        "circuit_id": CIRCUIT_ID,
        "scenario": scenario,
        "voltage": round(voltage, 2),
        "current": round(current, 2),
        "temperature": round(temperature, 2),
        "leakage_current": round(leakage_current, 2),
        "grounding_status": grounding_status
    })

    reading_number += 1


# ==========================================
# PHASE 1: NORMAL ELECTRICAL OPERATION
# 60 readings
# ==========================================

for i in range(60):

    add_reading(
        scenario="normal",
        current=random.uniform(4, 8),
        temperature=random.uniform(28, 38),
        leakage_current=random.uniform(0.2, 1.5)
    )


# ==========================================
# PHASE 2: DEVELOPING FIRE RISK
# 100 readings
# ==========================================

for i in range(100):

    progress = i / 99

    # Gradually increasing current
    current = 6 + (17 * progress)

    # Gradually increasing temperature
    temperature = 32 + (53 * progress)

    # Small random variations
    current += random.uniform(-0.5, 0.5)
    temperature += random.uniform(-1, 1)

    scenario = (
        "developing_fire"
        if i < 80
        else "fire_hazard"
    )

    add_reading(
        scenario=scenario,
        current=current,
        temperature=temperature,
        leakage_current=random.uniform(0.2, 1.5)
    )


# ==========================================
# PHASE 3: RETURN TO NORMAL
# 60 readings
# ==========================================

for i in range(60):

    progress = i / 59

    current = 23 - (16 * progress)
    temperature = 85 - (47 * progress)

    current += random.uniform(-0.4, 0.4)
    temperature += random.uniform(-1, 1)

    add_reading(
        scenario="recovery",
        current=current,
        temperature=temperature,
        leakage_current=random.uniform(0.2, 1.5)
    )


# ==========================================
# PHASE 4: DEVELOPING SHOCK RISK
# 100 readings
# ==========================================

for i in range(100):

    progress = i / 99

    leakage_current = 0.5 + (24.5 * progress)

    leakage_current += random.uniform(-0.4, 0.4)

    if i >= 75:
        grounding_status = "abnormal"
    else:
        grounding_status = "normal"

    scenario = (
        "developing_shock"
        if i < 80
        else "shock_hazard"
    )

    add_reading(
        scenario=scenario,
        current=random.uniform(4, 8),
        temperature=random.uniform(28, 40),
        leakage_current=leakage_current,
        grounding_status=grounding_status
    )


# ==========================================
# PHASE 5: NORMAL OPERATION AGAIN
# 40 readings
# ==========================================

for i in range(40):

    add_reading(
        scenario="normal",
        current=random.uniform(4, 8),
        temperature=random.uniform(28, 38),
        leakage_current=random.uniform(0.2, 1.5)
    )


# ==========================================
# PHASE 6: DEVELOPING COMBINED HAZARD
# 40 readings
# ==========================================

for i in range(40):

    progress = i / 39

    current = 6 + (17 * progress)
    temperature = 32 + (53 * progress)
    leakage_current = 0.5 + (24.5 * progress)

    current += random.uniform(-0.4, 0.4)
    temperature += random.uniform(-1, 1)
    leakage_current += random.uniform(-0.4, 0.4)

    scenario = (
        "developing_combined"
        if i < 30
        else "combined_hazard"
    )

    add_reading(
        scenario=scenario,
        current=current,
        temperature=temperature,
        leakage_current=leakage_current,
        grounding_status=(
            "abnormal" if i >= 25 else "normal"
        )
    )


# ==========================================
# CREATE DATAFRAME
# ==========================================

df = pd.DataFrame(readings)

df["timestamp"] = pd.to_datetime(df["timestamp"])


# ==========================================
# SAVE DATASET
# ==========================================

df.to_csv(
    "data/electrical_readings.csv",
    index=False
)


# ==========================================
# DISPLAY RESULTS
# ==========================================

print("\nPOWERGUARD AI - DATA GENERATED SUCCESSFULLY!")

print("\nHouse ID:", HOUSE_ID)
print("Meter ID:", METER_ID)
print("Circuit ID:", CIRCUIT_ID)

print("\nTotal Readings:", len(df))

print("\nFirst 10 Readings:")
print(df.head(10))

print("\nLast 10 Readings:")
print(df.tail(10))

print("\nScenario Distribution:")
print(df["scenario"].value_counts())

print("\nDataset Time Range:")
print("Start:", df["timestamp"].min())
print("End:", df["timestamp"].max())

print("\nSaved to: data/electrical_readings.csv")
