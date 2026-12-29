
import os
import json

from dotenv import load_dotenv
from google import genai

from agents.evidence import remove_simulator_metadata


class ConfidenceAgent:

    def __init__(self):

        load_dotenv()

        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY not found. Check your .env file."
            )

        self.client = genai.Client(api_key=api_key)

        self.model = os.getenv(
            "GEMINI_MODEL",
            "gemini-3.5-flash-lite"
        )

        self.allowed_confidence_levels = [
            "High",
            "Moderate",
            "Low",
            "Insufficient Evidence"
        ]

        self.allowed_decisions = [
            "accept_current_assessment",
            "request_more_investigation",
            "request_diagnosis_review",
            "escalate_for_human_review"
        ]

    def assess(self, investigation_report, diagnosis_report):

        if not isinstance(investigation_report, dict):
            raise ValueError("Invalid investigation report.")

        if not isinstance(diagnosis_report, dict):
            raise ValueError("Invalid diagnosis report.")

        evidence = investigation_report.get("evidence", [])
        causes = diagnosis_report.get("possible_causes", [])

        if not isinstance(evidence, list):
            raise ValueError("Investigation evidence must be a list.")

        if not isinstance(causes, list):
            raise ValueError("Diagnosis causes must be a list.")

        agent_reports = {
            "investigation_agent": investigation_report,
            "diagnosis_agent": diagnosis_report
        }
        agent_reports = remove_simulator_metadata(agent_reports)

        prompt = f"""
You are the independent Confidence Assessment Agent
of PowerGuard AI.

Review the findings from two other AI agents.

AGENT REPORTS:
{json.dumps(agent_reports, indent=2, default=str)}

YOUR RESPONSIBILITIES:

1. Evaluate evidence quality and relevance.
2. Compare investigation evidence with diagnosis hypotheses.
3. Identify missing information.
4. Identify disagreements between the agents.
5. Decide whether the assessment is sufficiently supported.
6. Choose the next action for the orchestrator.

CONFIDENCE LEVELS:

High
Moderate
Low
Insufficient Evidence

AVAILABLE DECISIONS:

accept_current_assessment
request_more_investigation
request_diagnosis_review
escalate_for_human_review

RULES:

- Never invent sensor readings.
- Never treat possible causes as confirmed faults.
- Do not invent probability percentages.
- Explain uncertainty honestly.
- This is simulated prototype data.
- Do not recommend touching live electrical equipment.
- All decisions must remain read-only.

Return ONLY valid JSON:

{{
    "confidence_level": "High",
    "decision": "accept_current_assessment",
    "evidence_quality": "Explanation",
    "missing_information": [],
    "inconsistencies": [],
    "reasoning": "Explanation of your decision"
}}
"""

        try:

            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt
            )

            if not response.text:
                raise ValueError("Gemini returned an empty response.")

            result_text = response.text.strip()

            if result_text.startswith("```"):
                result_text = result_text.replace(
                    "```json", ""
                ).replace("```", "").strip()

            ai_result = json.loads(result_text)

            confidence_level = ai_result.get("confidence_level")
            decision = ai_result.get("decision")

            if confidence_level not in self.allowed_confidence_levels:
                raise ValueError("Invalid confidence level from Gemini.")

            if decision not in self.allowed_decisions:
                raise ValueError("Invalid decision from Gemini.")

            missing_information = ai_result.get(
                "missing_information", []
            )

            inconsistencies = ai_result.get(
                "inconsistencies", []
            )

            if not isinstance(missing_information, list):
                raise ValueError("Invalid missing information.")

            if not isinstance(inconsistencies, list):
                raise ValueError("Invalid inconsistencies.")

            return {
                "confidence_level": confidence_level,
                "decision": decision,
                "evidence_quality": str(
                    ai_result.get("evidence_quality", "")
                ),
                "missing_information": missing_information,
                "inconsistencies": inconsistencies,
                "reasoning": str(
                    ai_result.get("reasoning", "")
                ),
                "supporting_evidence": evidence,
                "possible_causes": causes,
                "assessment_type": "Gemini AI reasoning",
                "ai_status": "Success"
            }

        except Exception as error:

            return {
                "confidence_level": "Insufficient Evidence",
                "decision": "escalate_for_human_review",
                "evidence_quality": "AI assessment could not be validated.",
                "missing_information": [],
                "inconsistencies": [],
                "reasoning": (
                    "Gemini assessment failed. "
                    "Human review is required."
                ),
                "supporting_evidence": evidence,
                "possible_causes": causes,
                "assessment_type": "AI assessment unavailable",
                "ai_status": "Failed",
                "ai_error": str(error)
            }
