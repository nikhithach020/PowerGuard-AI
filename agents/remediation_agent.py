import json
import math
import os
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

from agents.evidence import remove_simulator_metadata
from agents.risk_assessment import RiskImpactAssessment


NO_EXECUTION = True

_FOCUS_FIELD_LABELS = {
    "voltage": "voltage readings",
    "current": "current readings",
    "temperature": "temperature readings",
    "leakage_current": "leakage-current readings",
    "grounding_status": "grounding-status evidence",
    "shock_risk": "shock-risk flag",
    "fire_risk": "fire-risk flag",
    "early_warning": "early-warning flag",
    "temperature_change": "temperature-trend readings",
    "current_change": "current-trend readings",
    "leakage_change": "leakage-trend readings",
}


def _parse_boolean(value):
    if isinstance(value, bool):
        return value

    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n"}:
        return False
    return None


def _failure(status, reason):
    return {
        "status": status,
        "proposal": None,
        "reason": reason,
        "execution_status": "NO_EXECUTION",
    }


class RemediationAgent:
    """Creates review-only proposals from validated multi-agent evidence."""

    def __init__(self, client=None, model=None):
        if client is None:
            load_dotenv()

            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise ValueError(
                    "GEMINI_API_KEY not found. Check your .env file."
                )

            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=60000),
            )

        self.client = client
        self.model = model or os.getenv(
            "GEMINI_MODEL",
            "gemini-3.5-flash-lite",
        )

    @staticmethod
    def _validate_inputs(
        case_id,
        source_reading_id,
        investigation_report,
        diagnosis_report,
        confidence_report,
    ):
        if not isinstance(case_id, str) or not case_id.strip():
            return None, "A case ID is required."
        if (
            not isinstance(source_reading_id, str)
            or not source_reading_id.strip()
        ):
            return None, "A stable source reading ID is required."

        reports = (
            investigation_report,
            diagnosis_report,
            confidence_report,
        )
        if not all(isinstance(report, dict) for report in reports):
            return None, "All three upstream agent reports are required."

        if investigation_report.get("ai_status") != "Success":
            return None, "Investigation evidence is not complete."
        if diagnosis_report.get("ai_status") != "Success":
            return None, "Diagnosis evidence is not complete."
        if confidence_report.get("ai_status") != "Success":
            return None, "Confidence assessment is not complete."

        confidence_level = confidence_report.get("confidence_level")
        if confidence_level not in {"High", "Moderate"}:
            return None, "Evidence confidence is insufficient for a proposal."
        if confidence_report.get("decision") != "accept_current_assessment":
            return None, "The assessment requires further review."

        evidence = investigation_report.get("evidence")
        diagnosis_evidence = diagnosis_report.get("supporting_evidence")
        possible_causes = diagnosis_report.get("possible_causes")
        sensor_evidence = investigation_report.get("sensor_evidence")
        if (
            not isinstance(evidence, list)
            or not any(isinstance(item, str) and item.strip() for item in evidence)
            or not isinstance(diagnosis_evidence, list)
            or not any(
                isinstance(item, str) and item.strip()
                for item in diagnosis_evidence
            )
            or not isinstance(possible_causes, list)
            or not any(
                isinstance(item, str) and item.strip()
                for item in possible_causes
            )
            or not isinstance(sensor_evidence, dict)
            or not sensor_evidence
        ):
            return None, "Required sensor or diagnosis evidence is missing."

        for field in ("shock_risk", "fire_risk", "early_warning"):
            if field not in sensor_evidence:
                return None, f"Required sensor evidence is missing {field}."
            if _parse_boolean(sensor_evidence[field]) is None:
                return None, f"Sensor evidence {field} is invalid."

        for report in reports:
            report_source_id = report.get("source_reading_id")
            if (
                report_source_id is not None
                and report_source_id != source_reading_id
            ):
                return None, "Agent reports refer to different sensor readings."
        for report in (investigation_report, diagnosis_report):
            if report.get("source_reading_id") != source_reading_id:
                return None, "Investigation and diagnosis must match the stable reading ID."

        normalized_sensor_evidence = dict(sensor_evidence)
        for field in ("shock_risk", "fire_risk", "early_warning"):
            normalized_sensor_evidence[field] = _parse_boolean(
                sensor_evidence[field]
            )
        numeric_fields = {
            "voltage",
            "current",
            "temperature",
            "leakage_current",
            "temperature_change",
            "current_change",
            "leakage_change",
        }
        for field in numeric_fields.intersection(sensor_evidence):
            value = sensor_evidence[field]
            if value is None:
                continue
            if isinstance(value, bool):
                return None, f"Sensor evidence {field} is invalid."
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None, f"Sensor evidence {field} is invalid."
            if not math.isfinite(number):
                return None, f"Sensor evidence {field} is invalid."
            normalized_sensor_evidence[field] = number

        grounding_status = sensor_evidence.get("grounding_status")
        if grounding_status is not None:
            if not isinstance(grounding_status, str) or not grounding_status.strip():
                return None, "Sensor evidence grounding_status is invalid."

        hazard_type = RiskImpactAssessment.classify_hazard(
            investigation_report.get("status"),
            normalized_sensor_evidence,
        )
        if hazard_type is None:
            return None, "The reading does not contain supported hazard evidence."

        focus_fields = [
            field
            for field in _FOCUS_FIELD_LABELS
            if field in normalized_sensor_evidence
            and normalized_sensor_evidence[field] is not None
        ]
        if not focus_fields:
            return None, "No usable sensor evidence fields are available."

        return {
            "hazard_type": hazard_type,
            "confidence_level": confidence_level,
            "investigation_report": investigation_report,
            "diagnosis_report": diagnosis_report,
            "confidence_report": confidence_report,
            "sensor_evidence": normalized_sensor_evidence,
            "eligible_focus_fields": focus_fields,
        }, None

    @staticmethod
    def _decode_focus_fields(response_text, eligible_fields):
        if not isinstance(response_text, str) or not response_text.strip():
            raise ValueError("Gemini returned an empty response.")

        text = response_text.strip()
        if text.startswith("```"):
            text = text.removeprefix("```json").removeprefix("```")
            text = text.removesuffix("```").strip()

        result = json.loads(text)
        if not isinstance(result, dict):
            raise ValueError("Gemini response must be a JSON object.")

        focus_fields = result.get("review_focus_fields")
        if (
            not isinstance(focus_fields, list)
            or not focus_fields
            or not all(
                isinstance(field, str) and field in eligible_fields
                for field in focus_fields
            )
        ):
            raise ValueError("Gemini returned unsupported review evidence fields.")

        return list(dict.fromkeys(focus_fields))

    def plan(
        self,
        case_id: str,
        source_reading_id: str,
        investigation_report: dict[str, Any],
        diagnosis_report: dict[str, Any],
        confidence_report: dict[str, Any],
    ) -> dict[str, Any]:
        if NO_EXECUTION is not True:
            raise RuntimeError("Remediation planning is review-only.")

        validated, error = self._validate_inputs(
            case_id,
            source_reading_id,
            investigation_report,
            diagnosis_report,
            confidence_report,
        )
        if error:
            return _failure("not_generated", error)

        prompt_context = remove_simulator_metadata({
            "hazard_type": validated["hazard_type"],
            "eligible_review_focus_fields": (
                validated["eligible_focus_fields"]
            ),
            "investigation_report": validated["investigation_report"],
            "diagnosis_report": validated["diagnosis_report"],
            "confidence_report": validated["confidence_report"],
        })
        prompt = f"""
You are a read-only remediation planning assistant for simulated sensor
readings. Select only existing sensor evidence fields that a qualified
electrician should review. Do not prescribe electrical work, provide
switching instructions, or claim a fault is confirmed.

EVIDENCE PACKAGE:
{json.dumps(prompt_context, indent=2, default=str)}

Return ONLY valid JSON with this shape:
{{
  "review_focus_fields": ["temperature"]
}}

Every field must be copied exactly from eligible_review_focus_fields.
Do not add measurements, causes, or other evidence.
"""

        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
            )
        except (errors.APIError, OSError, TimeoutError, ConnectionError):
            return _failure(
                "failed",
                "Remediation planning could not be completed; no proposal was saved.",
            )

        try:
            focus_fields = self._decode_focus_fields(
                getattr(response, "text", None),
                validated["eligible_focus_fields"],
            )
        except (TypeError, ValueError):
            return _failure(
                "failed",
                "Remediation planning could not be validated; no proposal was saved.",
            )

        diagnosis_report = validated["diagnosis_report"]
        confidence_report = validated["confidence_report"]
        causes = [
            item.strip()
            for item in diagnosis_report["possible_causes"]
            if isinstance(item, str) and item.strip()
        ]
        supporting_evidence = list(dict.fromkeys(
            item.strip()
            for item in (
                validated["investigation_report"]["evidence"]
                + diagnosis_report["supporting_evidence"]
            )
            if isinstance(item, str) and item.strip()
        ))
        focus_labels = [
            _FOCUS_FIELD_LABELS[field]
            for field in focus_fields
        ]
        focus_text = ", ".join(focus_labels)

        risk_assessment = RiskImpactAssessment.assess(
            validated["hazard_type"],
            validated["confidence_level"],
            diagnosis_report,
            confidence_report,
            validated["sensor_evidence"],
        )
        uncertainty = list(risk_assessment["evidence_limitations"])
        inconsistencies = confidence_report.get("inconsistencies", [])
        if isinstance(inconsistencies, list):
            uncertainty.extend(
                item.strip()
                for item in inconsistencies
                if isinstance(item, str) and item.strip()
            )
        uncertainty = list(dict.fromkeys(uncertainty))

        proposal = {
            "case_id": case_id,
            "source_reading_id": source_reading_id,
            "hazard_type": validated["hazard_type"],
            "possible_root_cause": causes,
            "sensor_evidence": remove_simulator_metadata(
                validated["sensor_evidence"]
            ),
            "supporting_evidence": supporting_evidence,
            "review_focus_fields": focus_fields,
            "recommended_remediation": (
                "A qualified electrician should review the reported "
                f"{validated['hazard_type'].lower()} indicators in "
                f"{focus_text} and evaluate the listed hypotheses. This is "
                "a professional-review recommendation, not a work instruction."
            ),
            "recommendation_reasoning": (
                "This recommendation is based on the recorded hazard "
                "classification and supplied investigation/diagnosis evidence. "
                "The possible root causes remain hypotheses."
            ),
            "risk_level": risk_assessment["risk_level"],
            "risk_assessment": risk_assessment,
            "expected_impact": risk_assessment["expected_impact"],
            "validation_approach": (
                "A qualified electrician determines and documents an "
                "appropriate validation approach under applicable professional "
                "requirements. The software performs no tests."
            ),
            "rollback_considerations": (
                "No changes are applied by this software. A qualified "
                "professional must define any restoration or rollback plan "
                "before work is performed."
            ),
            "uncertainty": uncertainty,
            "professional_review_requirement": (
                "Qualified electrician review is required. Approval is only "
                "for professional review and never authorizes automatic work."
            ),
            "professional_review_required": True,
            "execution_status": "NO_EXECUTION",
        }
        return {
            "status": "ready_for_review",
            "proposal": proposal,
            "risk_assessment": risk_assessment,
            "execution_status": "NO_EXECUTION",
        }

    @staticmethod
    def persist(proposal: dict[str, Any]) -> str:
        if NO_EXECUTION is not True:
            raise RuntimeError("Remediation planning is review-only.")

        from database.approval_service import save_level2_proposal

        return save_level2_proposal(proposal)

    def plan_and_persist(
        self,
        case_id: str,
        source_reading_id: str,
        investigation_report: dict[str, Any],
        diagnosis_report: dict[str, Any],
        confidence_report: dict[str, Any],
    ) -> dict[str, Any]:
        result = self.plan(
            case_id,
            source_reading_id,
            investigation_report,
            diagnosis_report,
            confidence_report,
        )
        if result["status"] != "ready_for_review":
            return result

        result["proposal_id"] = self.persist(result["proposal"])
        return result
