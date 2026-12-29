from typing import Any


_HAZARD_PROFILES = {
    "Combined Electrical Hazard": {
        "risk_level": "Critical",
        "potential_consequences": [
            "Potential electric shock or fire exposure",
            "Potential injury or equipment damage",
        ],
    },
    "Electric Shock Hazard": {
        "risk_level": "Critical",
        "potential_consequences": [
            "Potential electric shock exposure",
            "Potential injury or equipment damage",
        ],
    },
    "Fire Hazard": {
        "risk_level": "High",
        "potential_consequences": [
            "Potential overheating or fire exposure",
            "Potential injury or equipment damage",
        ],
    },
    "Developing Electrical Risk": {
        "risk_level": "Moderate",
        "potential_consequences": [
            "An indicated trend may worsen if its cause is not assessed",
            "Potential equipment damage",
        ],
    },
}


class RiskImpactAssessment:
    """Conservative, evidence-bounded risk and impact assessment."""

    @staticmethod
    def classify_hazard(status: Any, sensor_evidence: dict[str, Any]):
        normalized_status = str(status or "").strip().lower()
        shock_risk = sensor_evidence.get("shock_risk") is True
        fire_risk = sensor_evidence.get("fire_risk") is True
        early_warning = sensor_evidence.get("early_warning") is True

        if "combined" in normalized_status and "hazard" in normalized_status:
            return "Combined Electrical Hazard"
        if shock_risk or (
            "shock" in normalized_status and "hazard" in normalized_status
        ):
            if fire_risk:
                return "Combined Electrical Hazard"
            return "Electric Shock Hazard"
        if fire_risk or (
            "fire" in normalized_status and "hazard" in normalized_status
        ):
            return "Fire Hazard"
        if early_warning or "developing hazard" in normalized_status:
            return "Developing Electrical Risk"
        return None

    @classmethod
    def assess(
        cls,
        hazard_type: str,
        diagnosis_confidence: str,
        diagnosis_report: dict[str, Any],
        confidence_report: dict[str, Any],
        sensor_evidence: dict[str, Any],
    ) -> dict[str, Any]:
        profile = _HAZARD_PROFILES.get(hazard_type)
        if profile is None:
            raise ValueError("Unsupported hazard classification.")

        missing_information = []
        for report in (diagnosis_report, confidence_report):
            candidate = report.get("missing_information", [])
            if isinstance(candidate, list):
                missing_information.extend(
                    item.strip()
                    for item in candidate
                    if isinstance(item, str) and item.strip()
                )

        evidence_limitations = [
            "Readings are simulated and have not been independently verified.",
            "A possible root cause is a hypothesis, not a confirmed physical fault.",
            "No on-site inspection or circuit-specific context is available.",
        ]
        evidence_limitations.extend(dict.fromkeys(missing_information))

        if hazard_type == "Combined Electrical Hazard":
            unresolved_risk = (
                "The reported shock and fire indicators remain unassessed; "
                "their physical condition and likelihood are unknown."
            )
        elif hazard_type == "Electric Shock Hazard":
            unresolved_risk = (
                "The reported shock indicator remains unassessed; the "
                "physical condition and likelihood are unknown."
            )
        elif hazard_type == "Fire Hazard":
            unresolved_risk = (
                "The reported fire indicator remains unassessed; the "
                "physical condition and likelihood are unknown."
            )
        else:
            unresolved_risk = (
                "The reported developing trend remains unassessed and may "
                "worsen; its physical significance is unknown."
            )

        return {
            "hazard_severity": profile["risk_level"],
            "risk_level": profile["risk_level"],
            "potential_consequences": list(
                profile["potential_consequences"]
            ),
            "risk_if_unresolved": unresolved_risk,
            "expected_impact": (
                "Qualified professional review may clarify the reported "
                "indicators and identify whether further work is needed. "
                "No correction or safety outcome is guaranteed."
            ),
            "diagnosis_confidence": diagnosis_confidence,
            "evidence_limitations": list(dict.fromkeys(evidence_limitations)),
            "sensor_evidence_fields": sorted(
                str(field) for field in sensor_evidence
            ),
        }
