
from agents.investigation_agent import InvestigationAgent
from agents.diagnosis_agent import DiagnosisAgent
from agents.confidence_agent import ConfidenceAgent
from agents.remediation_agent import RemediationAgent

from database.alert_service import generate_alert
from database.approval_service import find_case_id_for_source_reading
from database.monitor_store import (
    get_workflow_stage,
    save_workflow_stage
)


NO_EXECUTION = True


class AgentOrchestrator:

    MAX_REVIEW_ROUNDS = 1

    def __init__(self, data_path):

        print("\nInitializing PowerGuard AI Agents...")

        self.data_path = data_path

        self.investigation_agent = InvestigationAgent(data_path)
        self.diagnosis_agent = DiagnosisAgent(data_path)
        self.confidence_agent = ConfidenceAgent()
        self.remediation_agent = RemediationAgent()

        print("Investigation Agent: READY")
        print("Diagnosis Agent: READY")
        print("Confidence Agent: READY")
        print("Remediation Planning Agent: READY")
        print("Agent Orchestrator: READY")

    @staticmethod
    def _run_persisted_stage(source_reading_id, stage_key, operation):
        if source_reading_id is None:
            return operation()

        saved = get_workflow_stage(source_reading_id, stage_key)
        if saved is not None:
            return saved

        result = operation()
        return save_workflow_stage(
            source_reading_id,
            stage_key,
            result
        )

    def _create_level2_proposal(
        self,
        source_reading_id,
        investigation_report,
        diagnosis_report,
        confidence_report,
    ):
        not_generated = {
            "status": "not_generated",
            "persistence_status": "not_attempted",
            "proposal": None,
            "proposal_id": None,
            "execution_status": "NO_EXECUTION",
        }

        if (
            not isinstance(source_reading_id, str)
            or not source_reading_id.strip()
        ):
            return {
                **not_generated,
                "reason": "A stable source reading ID is required.",
            }
        if (
            investigation_report.get("ai_status") != "Success"
            or diagnosis_report.get("ai_status") != "Success"
            or confidence_report.get("ai_status") != "Success"
            or confidence_report.get("decision") != "accept_current_assessment"
            or confidence_report.get("confidence_level")
            not in {"High", "Moderate"}
        ):
            return {
                **not_generated,
                "reason": "Upstream evidence is incomplete or confidence is insufficient.",
            }

        try:
            case_id = find_case_id_for_source_reading(source_reading_id)
        except Exception as error:
            return {
                **not_generated,
                "status": "failed",
                "reason": f"Unable to resolve the assigned approval case: {error}",
            }
        if case_id is None:
            return {
                **not_generated,
                "reason": (
                    "No officer-assigned approval case exists for this "
                    "stable reading."
                ),
            }

        try:
            plan_result = self._run_persisted_stage(
                source_reading_id,
                "level2_remediation_plan",
                lambda: self.remediation_agent.plan(
                    case_id,
                    source_reading_id,
                    investigation_report,
                    diagnosis_report,
                    confidence_report,
                ),
            )
        except Exception as error:
            return {
                **not_generated,
                "status": "failed",
                "reason": f"Remediation planning failed: {error}",
            }

        if (
            not isinstance(plan_result, dict)
            or plan_result.get("status") != "ready_for_review"
            or not isinstance(plan_result.get("proposal"), dict)
        ):
            return {
                **not_generated,
                "status": (
                    plan_result.get("status", "failed")
                    if isinstance(plan_result, dict)
                    else "failed"
                ),
                "reason": (
                    plan_result.get("reason", "Proposal validation failed.")
                    if isinstance(plan_result, dict)
                    else "Remediation planner returned an invalid result."
                ),
            }

        proposal = plan_result["proposal"]
        if (
            proposal.get("case_id") != case_id
            or proposal.get("source_reading_id") != source_reading_id
            or proposal.get("execution_status") != "NO_EXECUTION"
            or proposal.get("professional_review_required") is not True
        ):
            return {
                **not_generated,
                "status": "failed",
                "reason": "Proposal identity or safety validation failed.",
            }

        try:
            persistence_result = self._run_persisted_stage(
                source_reading_id,
                "level2_proposal_persistence",
                lambda: {
                    "proposal_id": self.remediation_agent.persist(proposal),
                    "persistence_status": "persisted",
                },
            )
        except Exception as error:
            return {
                "status": "failed",
                "persistence_status": "failed",
                "proposal": proposal,
                "proposal_id": None,
                "execution_status": "NO_EXECUTION",
                "reason": f"Proposal persistence failed: {error}",
            }

        if (
            not isinstance(persistence_result, dict)
            or not isinstance(persistence_result.get("proposal_id"), str)
            or not persistence_result["proposal_id"]
        ):
            return {
                "status": "failed",
                "persistence_status": "failed",
                "proposal": proposal,
                "proposal_id": None,
                "execution_status": "NO_EXECUTION",
                "reason": "Proposal persistence returned no proposal ID.",
            }

        return {
            "status": "persisted",
            "persistence_status": persistence_result.get(
                "persistence_status",
                "persisted",
            ),
            "proposal": proposal,
            "proposal_id": persistence_result["proposal_id"],
            "execution_status": "NO_EXECUTION",
        }

    # ---------------------------------------------
    # REFRESH SENSOR DATA
    # ---------------------------------------------

    def refresh_agents(self):

        self.investigation_agent.refresh_data()
        self.diagnosis_agent.refresh_data()

        if len(self.investigation_agent.df) != len(
            self.diagnosis_agent.df
        ):
            raise ValueError(
                "Investigation and Diagnosis datasets do not match."
            )

    # ---------------------------------------------
    # MAIN AGENTIC WORKFLOW
    # ---------------------------------------------

    def run_workflow(self, row_index, source_reading_id=None):

        if NO_EXECUTION is not True:
            raise RuntimeError("Physical execution is disabled.")

        if not isinstance(row_index, int):
            raise ValueError(
                "Reading index must be an integer."
            )

        self.refresh_agents()

        if row_index < 0 or row_index >= len(
            self.investigation_agent.df
        ):
            raise IndexError(
                "Invalid reading index."
            )

        print("\n====================================")
        print("POWERGUARD AI AGENTIC WORKFLOW")
        print("====================================")

        agent_trace = []

        # -----------------------------------------
        # STAGE 1: INVESTIGATION AGENT
        # -----------------------------------------

        print("\nStage 1: Investigation Agent")

        investigation_report = self._run_persisted_stage(
            source_reading_id,
            "initial_investigation",
            lambda: self.investigation_agent.investigate(
                row_index,
                source_reading_id=source_reading_id
            )
        )

        agent_trace.append({
            "stage": "Initial Investigation",
            "agent": "Investigation Agent",
            "action": "Investigated sensor and trend evidence",
            "status": investigation_report.get("ai_status")
        })

        # -----------------------------------------
        # STAGE 2: DIAGNOSIS AGENT
        # -----------------------------------------

        print("\nStage 2: Diagnosis Agent")

        diagnosis_report = self._run_persisted_stage(
            source_reading_id,
            "initial_diagnosis",
            lambda: self.diagnosis_agent.diagnose(
                row_index,
                investigation_report=investigation_report,
                source_reading_id=source_reading_id
            )
        )

        agent_trace.append({
            "stage": "Initial Diagnosis",
            "agent": "Diagnosis Agent",
            "action": "Analysed possible root causes using investigation findings",
            "status": diagnosis_report.get("ai_status")
        })

        # -----------------------------------------
        # STAGE 3: CONFIDENCE AGENT
        # -----------------------------------------

        print("\nStage 3: Confidence Assessment Agent")

        confidence_report = self._run_persisted_stage(
            source_reading_id,
            "initial_confidence",
            lambda: self.confidence_agent.assess(
                investigation_report,
                diagnosis_report
            )
        )

        agent_trace.append({
            "stage": "Initial Confidence Assessment",
            "agent": "Confidence Agent",
            "action": "Evaluated evidence and agent reports",
            "decision": confidence_report.get("decision"),
            "status": confidence_report.get("ai_status")
        })

        decision = confidence_report.get("decision")

        workflow_decision = ""
        review_rounds = 0

        # -----------------------------------------
        # STAGE 4: ORCHESTRATOR DECISION
        # -----------------------------------------

        print("\nStage 4: Orchestrator Coordination")

        if confidence_report.get("ai_status") == "Failed":

            workflow_decision = "Human review required"

        elif decision == "accept_current_assessment":

            workflow_decision = "Assessment accepted"

        elif decision == "escalate_for_human_review":

            workflow_decision = "Human review required"

        elif decision in [
            "request_more_investigation",
            "request_diagnosis_review"
        ]:

            review_rounds = 1

            review_question = confidence_report.get(
                "reasoning",
                "Reassess the available electrical evidence."
            )

            missing_information = confidence_report.get(
                "missing_information",
                []
            )

            if not isinstance(missing_information, list):
                missing_information = []

            # -------------------------------------
            # DELEGATE TO INVESTIGATION AGENT
            # -------------------------------------

            if decision == "request_more_investigation":

                print(
                    "\nOrchestrator delegating additional "
                    "investigation..."
                )

                investigation_report = self._run_persisted_stage(
                    source_reading_id,
                    "follow_up_investigation",
                    lambda: self.investigation_agent.investigate(
                        row_index,
                        follow_up_question=review_question,
                        missing_information=missing_information,
                        previous_report=investigation_report,
                        source_reading_id=source_reading_id
                    )
                )

                agent_trace.append({
                    "stage": "Follow-up Review",
                    "agent": "Investigation Agent",
                    "action": "Performed additional investigation",
                    "status": investigation_report.get("ai_status")
                })

                # Diagnosis reviews the new findings.

                print(
                    "\nDiagnosis Agent reviewing updated findings..."
                )

                diagnosis_report = self._run_persisted_stage(
                    source_reading_id,
                    "follow_up_diagnosis",
                    lambda: self.diagnosis_agent.diagnose(
                        row_index,
                        review_question=(
                            "Review the updated investigation findings "
                            "and reassess your possible root causes."
                        ),
                        investigation_report=investigation_report,
                        previous_report=diagnosis_report,
                        source_reading_id=source_reading_id
                    ),
                )

                agent_trace.append({
                    "stage": "Follow-up Review",
                    "agent": "Diagnosis Agent",
                    "action": "Reassessed diagnosis using updated findings",
                    "status": diagnosis_report.get("ai_status")
                })

            # -------------------------------------
            # DELEGATE TO DIAGNOSIS AGENT
            # -------------------------------------

            else:

                print(
                    "\nOrchestrator delegating diagnosis review..."
                )

                diagnosis_report = self._run_persisted_stage(
                    source_reading_id,
                    "follow_up_diagnosis",
                    lambda: self.diagnosis_agent.diagnose(
                        row_index,
                        review_question=review_question,
                        investigation_report=investigation_report,
                        previous_report=diagnosis_report,
                        source_reading_id=source_reading_id
                    )
                )

                agent_trace.append({
                    "stage": "Follow-up Review",
                    "agent": "Diagnosis Agent",
                    "action": "Reviewed and reassessed previous diagnosis",
                    "status": diagnosis_report.get("ai_status")
                })

            # -------------------------------------
            # STAGE 5: FINAL CONFIDENCE ASSESSMENT
            # -------------------------------------

            print("\nStage 5: Final Confidence Assessment")

            confidence_report = self._run_persisted_stage(
                source_reading_id,
                "final_confidence",
                lambda: self.confidence_agent.assess(
                    investigation_report,
                    diagnosis_report
                )
            )

            agent_trace.append({
                "stage": "Final Confidence Assessment",
                "agent": "Confidence Agent",
                "action": "Reassessed updated investigation and diagnosis",
                "decision": confidence_report.get("decision"),
                "status": confidence_report.get("ai_status")
            })

            if confidence_report.get("ai_status") == "Failed":

                workflow_decision = "Human review required"

            elif confidence_report.get("decision") == (
                "accept_current_assessment"
            ):

                workflow_decision = (
                    "Assessment accepted after review"
                )

            else:

                workflow_decision = (
                    "Human review required - review limit reached"
                )

        else:

            workflow_decision = "Human review required"

        # -----------------------------------------
        # STAGE 6: LEVEL 2 REMEDIATION PROPOSAL
        # -----------------------------------------

        print("\nStage 6: Level 2 Remediation Proposal")

        level2_proposal = self._create_level2_proposal(
            source_reading_id,
            investigation_report,
            diagnosis_report,
            confidence_report,
        )
        agent_trace.append({
            "stage": "Level 2 Remediation Proposal",
            "agent": "Remediation Planning and Risk Assessment",
            "action": (
                "Persisted a proposal for professional review"
                if level2_proposal.get("persistence_status") == "persisted"
                else "No proposal persisted"
            ),
            "status": level2_proposal.get("status"),
        })

        # -----------------------------------------
        # STAGE 7: ALERT GENERATION
        # -----------------------------------------

        print("\nStage 6: Alert Generation")

        # Pass complete agent reports so that
        # Alert Service can evaluate actual evidence.

        alert_input = {

            "reading_index": row_index,

            "scenario": investigation_report.get("scenario"),

            "source_reading_id": source_reading_id,

            "status": investigation_report.get("status"),

            "investigation": investigation_report,

            "diagnosis": diagnosis_report,

            "confidence": confidence_report,

            "orchestrator_decision": workflow_decision

        }

        alert_result = self._run_persisted_stage(
            source_reading_id,
            "alert_generation",
            lambda: generate_alert(
                alert_input,
                source_reading_id=source_reading_id
            )
        )

        if alert_result.get("success"):

            print("\nAlert saved successfully!")

            print(
                "Alert ID:",
                alert_result.get("alert_id")
            )

            print(
                "Alert Type:",
                alert_result.get("alert_type")
            )

            print(
                "Severity:",
                alert_result.get("severity")
            )

        else:

            print(
                "\nNo alert:",
                alert_result.get("message")
            )

        agent_trace.append({
            "stage": "Alert Generation",
            "agent": "Alert Service",
            "action": (
                "Alert saved to database"
                if alert_result.get("success")
                else "No supported hazard evidence"
            ),
            "status": (
                "Success"
                if alert_result.get("success")
                else "Not required"
            )
        })

        # -----------------------------------------
        # FINAL REPORT
        # -----------------------------------------

        final_report = {

            "reading_index": row_index,

            "scenario": investigation_report.get("scenario"),

            "source_reading_id": source_reading_id,

            "status": investigation_report.get("status"),

            "investigation": investigation_report,

            "diagnosis": diagnosis_report,

            "confidence": confidence_report,

            "orchestrator_decision": workflow_decision,

            "review_rounds": review_rounds,

            "level2_proposal": level2_proposal,

            "alert": alert_result,

            "agent_trace": agent_trace,

            "workflow_status": "Completed"

        }

        print("\n====================================")
        print("POWERGUARD AI WORKFLOW COMPLETED")
        print("====================================")

        return final_report
