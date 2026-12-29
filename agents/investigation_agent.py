
import os
import json
import time
import pandas as pd

from dotenv import load_dotenv
from google import genai
from google.genai import types

from agents.evidence import remove_simulator_metadata
from monitoring.reading_identity import (
    sensor_evidence_payload,
    stable_reading_identity
)


class InvestigationAgent:

    def __init__(self, data_path):

        load_dotenv()

        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY not found. Check your .env file."
            )

        http_options = types.HttpOptions(
            timeout=60000
        )

        self.client = genai.Client(
            api_key=api_key,
            http_options=http_options
        )

        self.model = os.getenv(
            "GEMINI_MODEL",
            "gemini-3.5-flash-lite"
        )

        self.data_path = data_path
        self.df = pd.read_csv(data_path)

        self.required_columns = [
            "status",
            "shock_risk",
            "fire_risk",
            "leakage_current",
            "grounding_status",
            "current",
            "temperature",
            "early_warning"
        ]

        missing = [
            column for column in self.required_columns
            if column not in self.df.columns
        ]

        if missing:
            raise ValueError(
                f"Missing required columns: {missing}"
            )

        print(
            "[Investigation Agent] Initialized successfully.",
            flush=True
        )

    # ---------------------------------------------
    # REFRESH SENSOR DATA
    # ---------------------------------------------

    def refresh_data(self):

        self.df = pd.read_csv(self.data_path)

    # ---------------------------------------------
    # BOOLEAN VALIDATION
    # ---------------------------------------------

    def parse_boolean(self, value):

        if value is None or pd.isna(value):
            raise ValueError("Missing Boolean sensor value.")

        if isinstance(value, bool):
            return value

        normalized = str(value).strip().lower()

        if normalized in ["true", "1", "yes", "y"]:
            return True

        if normalized in ["false", "0", "no", "n"]:
            return False

        raise ValueError(
            f"Invalid Boolean sensor value: {value}"
        )

    # ---------------------------------------------
    # SAFE NUMERIC CONVERSION
    # ---------------------------------------------

    def get_number(self, row, column):

        if column not in row.index or pd.isna(row[column]):
            return None

        return float(row[column])

    # ---------------------------------------------
    # INVESTIGATION AGENT
    # ---------------------------------------------

    def investigate(
        self,
        row_index,
        follow_up_question=None,
        missing_information=None,
        previous_report=None,
        source_reading_id=None
    ):

        if not isinstance(row_index, int):
            raise ValueError(
                "Reading index must be an integer."
            )

        # Load the latest available readings.
        self.refresh_data()

        if row_index < 0 or row_index >= len(self.df):
            raise IndexError(
                "Invalid reading index."
            )

        row = self.df.iloc[row_index]

        identity = None
        if "reading_id" in row.index and "timestamp" in row.index:
            identity = stable_reading_identity(
                row,
                os.path.basename(self.data_path)
            )

        if (
            source_reading_id is not None
            and (
                identity is None
                or identity["source_reading_id"] != source_reading_id
            )
        ):
            raise ValueError(
                "Sensor reading changed while the investigation was starting."
            )

        print(
            f"\n[Investigation Agent] Examining reading "
            f"{row_index + 1}...",
            flush=True
        )

        evidence = []

        # -----------------------------------------
        # SENSOR FLAGS
        # -----------------------------------------

        shock_risk = self.parse_boolean(
            row["shock_risk"]
        )

        fire_risk = self.parse_boolean(
            row["fire_risk"]
        )

        early_warning = self.parse_boolean(row["early_warning"])

        warning_type = str(
            row.get("warning_type", "No Warning")
        )

        grounding_status = str(
            row["grounding_status"]
        ).strip().lower()

        current = self.get_number(row, "current")
        temperature = self.get_number(row, "temperature")
        leakage = self.get_number(row, "leakage_current")

        # -----------------------------------------
        # SHOCK-RELATED EVIDENCE
        # -----------------------------------------

        if shock_risk:
            evidence.append(
                "Sensor detection indicates a possible shock risk."
            )

        if leakage is not None and leakage > 10:
            evidence.append(
                f"High leakage current detected: {leakage} mA"
            )

        if grounding_status == "abnormal":
            evidence.append(
                "Grounding status is marked abnormal."
            )

        # -----------------------------------------
        # FIRE-RELATED EVIDENCE
        # -----------------------------------------

        if fire_risk:
            evidence.append(
                "Sensor detection indicates a possible fire risk."
            )

        if current is not None and current > 15:
            evidence.append(
                f"High current detected: {current} A"
            )

        if temperature is not None and temperature > 60:
            evidence.append(
                f"High temperature detected: {temperature} °C"
            )

        # -----------------------------------------
        # EARLY-WARNING TREND EVIDENCE
        # -----------------------------------------

        trend_columns = [
            "temperature_change",
            "current_change",
            "leakage_change"
        ]

        trend_data = {}

        for column in trend_columns:

            value = self.get_number(row, column)

            if value is not None:
                trend_data[column] = value

        trend_evidence = str(
            row.get("trend_evidence", "")
        )

        if early_warning:

            evidence.append(
                "Early-warning indicator detected from sensor trends."
            )

        if warning_type.strip().lower() == "developing hazard":

            evidence.append(
                "Detection system identified a developing hazard."
            )

        for column, value in trend_data.items():

            if column == "temperature_change" and value >= 4:
                evidence.append(
                    f"Temperature increased by {value} °C "
                    "compared with the earlier reading."
                )

            elif column == "current_change" and value >= 1:
                evidence.append(
                    f"Current increased by {value} A "
                    "compared with the earlier reading."
                )

            elif column == "leakage_change" and value >= 2:
                evidence.append(
                    f"Leakage current increased by {value} mA "
                    "compared with the earlier reading."
                )

        if (
            trend_evidence
            and trend_evidence.strip().lower()
            not in ["", "nan", "none", "no trend"]
        ):
            evidence.append(
                f"Detection trend evidence: {trend_evidence}"
            )

        # -----------------------------------------
        # SENSOR INFORMATION FOR GEMINI
        # -----------------------------------------

        sensor_data = {

            "status": str(row["status"]),

            "voltage": self.get_number(row, "voltage"),

            "current": current,

            "temperature": temperature,

            "leakage_current": leakage,

            "grounding_status": str(
                row["grounding_status"]
            ),

            "shock_risk": shock_risk,

            "fire_risk": fire_risk,

            "early_warning": early_warning,

            "warning_type": warning_type,

            "trend_measurements": trend_data,

            "trend_evidence": trend_evidence,

            "python_detected_evidence": evidence
        }

        is_follow_up = bool(
            follow_up_question or missing_information
        )

        report = {

            "scenario": (
                str(row["scenario"])
                if "scenario" in row.index
                else None
            ),

            "status": str(row["status"]),

            "source_reading_id": (
                identity["source_reading_id"]
                if identity
                else source_reading_id
            ),

            "sensor_evidence": sensor_evidence_payload(row),

            "evidence": evidence,

            "trend_evidence": trend_data,

            "conclusion": "",

            "gemini_analysis": "",

            "ai_status": "",

            "investigation_type": (
                "Follow-up investigation"
                if is_follow_up
                else "Initial investigation"
            )
        }

        # -----------------------------------------
        # DECIDE WHETHER AI INVESTIGATION IS NEEDED
        # -----------------------------------------

        if not evidence and not is_follow_up:

            report["conclusion"] = (
                "No abnormal sensor or trend evidence "
                "was found in this reading."
            )

            report["gemini_analysis"] = (
                "No additional AI investigation was required."
            )

            report["ai_status"] = "Not required"

            print(
                "[Investigation Agent] No abnormal evidence.",
                flush=True
            )

            return report

        # -----------------------------------------
        # PREPARE PREVIOUS AGENT CONTEXT
        # -----------------------------------------

        previous_context = json.dumps(
            remove_simulator_metadata(previous_report or {}),
            indent=2,
            default=str
        )

        prompt = f"""
You are the Investigation Agent of PowerGuard AI.

You are an AI agent responsible for investigating
electrical risk indicators using simulated sensor readings.

Your task is to reason about the sensor measurements,
risk flags, and changes in readings over time.

SENSOR DATA:
{json.dumps(sensor_data, indent=2)}

INVESTIGATION TYPE:
{
    "Follow-up investigation requested by the orchestrator."
    if is_follow_up
    else "Initial investigation."
}

FOLLOW-UP QUESTION:
{follow_up_question or "No specific follow-up question."}

MISSING INFORMATION REQUESTED:
{json.dumps(remove_simulator_metadata(missing_information or []), indent=2)}

PREVIOUS INVESTIGATION REPORT:
{previous_context}

YOUR RESPONSIBILITIES:

1. Independently analyse the supplied sensor information.
2. Investigate both immediate hazards and developing risks.
3. Examine trends even when the current status is Normal.
4. Determine whether the trend measurements support a
   developing electrical risk.
5. Answer follow-up questions from the orchestrator.
6. Identify missing evidence and uncertainty.
7. Explain what additional evidence would help.
8. Recommend safe next steps.

IMPORTANT DISTINCTIONS:

- Sensor measurements are evidence.
- Trend measurements are evidence.
- Detection flags are evidence.
- A Normal status does not automatically mean that
  developing risk indicators should be ignored.
- Do not use simulator scenario labels as evidence.
- Do not assume a hazard is confirmed merely because
  a developing-risk indicator exists.
- Distinguish immediate hazards from early-warning indicators.

RULES:

- Use only the supplied sensor information.
- Never invent measurements.
- Do not claim possible causes are confirmed.
- Clearly identify unavailable information.
- Never recommend touching live electrical equipment.
- Recommend qualified electrician inspection when appropriate.
- This is a simulated software prototype.
- Your investigation is read-only.

Return a structured investigation report with:

OBSERVATIONS:
TREND ANALYSIS:
SUPPORTING EVIDENCE:
POSSIBLE RISK INDICATORS:
UNAVAILABLE INFORMATION:
FOLLOW-UP FINDINGS:
RECOMMENDED NEXT STEP:
"""

        # -----------------------------------------
        # GEMINI AI INVESTIGATION
        # -----------------------------------------

        try:

            print(
                "[Investigation Agent] Sending sensor and "
                "trend evidence to Gemini...",
                flush=True
            )

            start_time = time.time()

            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt
            )

            elapsed = round(
                time.time() - start_time, 2
            )

            if not response.text:

                raise ValueError(
                    "Gemini returned an empty response."
                )

            report["gemini_analysis"] = response.text

            report["conclusion"] = (
                "AI investigation completed using sensor "
                "and trend evidence."
            )

            report["ai_status"] = "Success"

            print(
                f"[Investigation Agent] Gemini responded "
                f"in {elapsed} seconds.",
                flush=True
            )

            print(
                "[Investigation Agent] Investigation completed.",
                flush=True
            )

        except Exception as error:

            report["gemini_analysis"] = (
                "Gemini investigation failed. "
                "Python-detected sensor and trend evidence "
                "remains available."
            )

            report["conclusion"] = (
                "Investigation completed with AI unavailable."
            )

            report["ai_status"] = "Failed"

            report["ai_error"] = str(error)

            print(
                "\n[Investigation Agent] GEMINI ERROR:",
                str(error),
                flush=True
            )

        return report
