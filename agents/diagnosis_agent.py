
import os
import json
import time
import pandas as pd

from dotenv import load_dotenv
from google import genai
from google.genai import types

from agents.evidence import remove_simulator_metadata
from monitoring.reading_identity import stable_reading_identity


class DiagnosisAgent:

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
            "current",
            "temperature",
            "leakage_current",
            "grounding_status",
            "shock_risk",
            "fire_risk",
            "early_warning"
        ]

        missing = [
            col for col in self.required_columns
            if col not in self.df.columns
        ]

        if missing:
            raise ValueError(
                f"Missing required columns: {missing}"
            )

        print(
            "[Diagnosis Agent] Initialized successfully.",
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

        value = pd.to_numeric(
            row[column],
            errors="coerce"
        )

        if pd.isna(value):
            return None

        return float(value)

    # ---------------------------------------------
    # DIAGNOSIS AGENT
    # ---------------------------------------------

    def diagnose(
        self,
        row_index,
        review_question=None,
        investigation_report=None,
        previous_report=None,
        source_reading_id=None
    ):

        if not isinstance(row_index, int):
            raise ValueError(
                "Reading index must be an integer."
            )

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
                "Sensor reading changed while the diagnosis was starting."
            )

        print(
            f"\n[Diagnosis Agent] Analysing reading "
            f"{row_index + 1}...",
            flush=True
        )

        # -----------------------------------------
        # SENSOR MEASUREMENTS
        # -----------------------------------------

        current = self.get_number(row, "current")
        temperature = self.get_number(row, "temperature")
        leakage = self.get_number(row, "leakage_current")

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

        # -----------------------------------------
        # TREND MEASUREMENTS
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

        # -----------------------------------------
        # PYTHON-BASED EVIDENCE
        # -----------------------------------------

        possible_causes = []
        evidence = []

        # Shock-related evidence

        if shock_risk:
            evidence.append(
                "Sensor detection indicates a possible shock risk."
            )

        if leakage is not None and leakage > 10:

            possible_causes.append(
                "Possible electrical leakage or insulation fault"
            )

            evidence.append(
                f"Leakage current: {leakage} mA"
            )

        if grounding_status == "abnormal":

            possible_causes.append(
                "Possible grounding system fault"
            )

            evidence.append(
                "Grounding status is abnormal."
            )

        # Fire-related evidence

        if fire_risk:
            evidence.append(
                "Sensor detection indicates a possible fire risk."
            )

        if current is not None and current > 15:

            possible_causes.append(
                "Possible circuit overload"
            )

            evidence.append(
                f"Current reading: {current} A"
            )

        if temperature is not None and temperature > 60:

            possible_causes.append(
                "Possible overheating or poor connection"
            )

            evidence.append(
                f"Temperature reading: {temperature} °C"
            )

        # Developing-risk evidence

        if early_warning:

            evidence.append(
                "Early-warning indicator detected from "
                "changes in sensor readings."
            )

        if warning_type.strip().lower() == "developing hazard":

            evidence.append(
                "Detection system identified a developing hazard."
            )

        if trend_data.get("temperature_change", 0) >= 4:

            possible_causes.append(
                "Possible developing thermal stress"
            )

            evidence.append(
                f"Temperature increased by "
                f"{trend_data['temperature_change']} °C."
            )

        if trend_data.get("current_change", 0) >= 1:

            possible_causes.append(
                "Possible increasing electrical load"
            )

            evidence.append(
                f"Current increased by "
                f"{trend_data['current_change']} A."
            )

        if trend_data.get("leakage_change", 0) >= 2:

            possible_causes.append(
                "Possible developing insulation or leakage issue"
            )

            evidence.append(
                f"Leakage current increased by "
                f"{trend_data['leakage_change']} mA."
            )

        if (
            trend_evidence
            and trend_evidence.strip().lower()
            not in ["", "nan", "none", "no trend"]
        ):

            evidence.append(
                f"Detection trend evidence: {trend_evidence}"
            )

        # Remove duplicate possible causes.

        possible_causes = list(
            dict.fromkeys(possible_causes)
        )

        # -----------------------------------------
        # REVIEW CONTEXT
        # -----------------------------------------

        is_review = bool(
            review_question
            or investigation_report
            or previous_report
        )

        report = {

            "status": str(row["status"]),

            "source_reading_id": (
                identity["source_reading_id"]
                if identity
                else source_reading_id
            ),

            "possible_causes": possible_causes,

            "supporting_evidence": evidence,

            "trend_evidence": trend_data,

            "gemini_diagnosis": "",

            "ai_status": "",

            "review_type": (
                "Diagnosis review"
                if is_review
                else "Initial diagnosis"
            ),

            "recommendation": (
                "Arrange inspection by a qualified electrician. "
                "Do not touch suspected faulty electrical equipment."
            ) if evidence else (
                "Continue monitoring according to the prototype."
            )
        }

        # -----------------------------------------
        # SKIP ONLY WHEN NO EVIDENCE OR REVIEW
        # -----------------------------------------

        if not evidence and not is_review:

            report["gemini_diagnosis"] = (
                "No abnormal sensor or trend evidence was "
                "identified. Gemini diagnosis was not requested."
            )

            report["ai_status"] = "Not required"

            print(
                "[Diagnosis Agent] No abnormal evidence.",
                flush=True
            )

            return report

        # -----------------------------------------
        # GEMINI SENSOR CONTEXT
        # -----------------------------------------

        sensor_data = {

            "status": str(row["status"]),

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

            "python_possible_causes": possible_causes,

            "supporting_evidence": evidence
        }

        prompt = f"""
You are the Diagnosis Agent of PowerGuard AI.

You are an independent AI reasoning agent.

Your responsibility is to analyse electrical sensor
measurements and identify possible root-cause hypotheses.

SENSOR DATA:
{json.dumps(sensor_data, indent=2)}

INVESTIGATION AGENT REPORT:
{json.dumps(remove_simulator_metadata(investigation_report or {}), indent=2, default=str)}

PREVIOUS DIAGNOSIS:
{json.dumps(remove_simulator_metadata(previous_report or {}), indent=2, default=str)}

REVIEW QUESTION:
{review_question or "No specific review question."}

YOUR RESPONSIBILITIES:

1. Independently analyse sensor measurements.
2. Identify possible root causes.
3. Analyse developing risks using sensor trends.
4. Explain evidence supporting each hypothesis.
5. Examine the Investigation Agent's findings.
6. Reconsider previous diagnoses during review.
7. Identify missing information and uncertainty.
8. Explain whether an earlier assessment should be
   retained, modified, or considered inconclusive.
9. Recommend safe next steps.

IMPORTANT DISTINCTIONS:

- Sensor measurements are evidence.
- Trend measurements are evidence.
- Detection flags are evidence.
- A Normal status does not automatically mean
  developing risk indicators should be ignored.
- A trend indicator does not prove a fault.
- Do not use simulator scenario labels as evidence.
- Treat possible causes as hypotheses, not confirmed faults.

RULES:

- Use only supplied sensor information.
- Never invent readings.
- Never claim a possible cause is confirmed.
- Do not invent confidence percentages.
- Clearly identify unavailable information.
- Never recommend touching live electrical equipment.
- Recommend qualified electrical inspection.
- This is a simulated software prototype.
- Your analysis is read-only.

Use these headings:

POSSIBLE ROOT CAUSES:
EVIDENCE ANALYSIS:
TREND ANALYSIS:
INVESTIGATION AGENT REVIEW:
PREVIOUS DIAGNOSIS REVIEW:
MISSING INFORMATION:
SAFETY RECOMMENDATION:
"""

        # -----------------------------------------
        # GEMINI AI REASONING
        # -----------------------------------------

        try:

            print(
                "[Diagnosis Agent] Sending sensor and "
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

            report["gemini_diagnosis"] = response.text

            report["ai_status"] = "Success"

            print(
                f"[Diagnosis Agent] Gemini responded "
                f"in {elapsed} seconds.",
                flush=True
            )

            print(
                "[Diagnosis Agent] Diagnosis completed.",
                flush=True
            )

        except Exception as error:

            report["gemini_diagnosis"] = (
                "Gemini diagnosis could not be completed. "
                "Python-based sensor and trend findings "
                "remain available."
            )

            report["ai_status"] = "Failed"

            report["ai_error"] = str(error)

            print(
                "\n[Diagnosis Agent] GEMINI ERROR:",
                str(error),
                flush=True
            )

        return report
