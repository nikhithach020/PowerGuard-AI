
from agents.investigation_agent import InvestigationAgent
from agents.diagnosis_agent import DiagnosisAgent
from agents.confidence_agent import ConfidenceAgent

from database.alert_service import generate_alert


class AgentOrchestrator:

    MAX_REVIEW_ROUNDS = 1

    def __init__(self, data_path):

        print("\nInitializing PowerGuard AI Agents...")

        self.data_path = data_path

        self.investigation_agent = InvestigationAgent(data_path)
        self.diagnosis_agent = DiagnosisAgent(data_path)
        self.confidence_agent = ConfidenceAgent()

        print("Investigation Agent: READY")
        print("Diagnosis Agent: READY")
        print("Confidence Agent: READY")
        print("Agent Orchestrator: READY")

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

    def run_workflow(self, row_index):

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

        investigation_report = (
            self.investigation_agent.investigate(row_index)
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

        diagnosis_report = (
            self.diagnosis_agent.diagnose(
                row_index,
                investigation_report=investigation_report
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

        confidence_report = self.confidence_agent.assess(
            investigation_report,
            diagnosis_report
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

                investigation_report = (
                    self.investigation_agent.investigate(
                        row_index,
                        follow_up_question=review_question,
                        missing_information=missing_information,
                        previous_report=investigation_report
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

                diagnosis_report = self.diagnosis_agent.diagnose(
                    row_index,
                    review_question=(
                        "Review the updated investigation findings "
                        "and reassess your possible root causes."
                    ),
                    investigation_report=investigation_report,
                    previous_report=diagnosis_report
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

                diagnosis_report = self.diagnosis_agent.diagnose(
                    row_index,
                    review_question=review_question,
                    investigation_report=investigation_report,
                    previous_report=diagnosis_report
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

            confidence_report = self.confidence_agent.assess(
                investigation_report,
                diagnosis_report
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
        # STAGE 6: ALERT GENERATION
        # -----------------------------------------

        print("\nStage 6: Alert Generation")

        # Pass complete agent reports so that
        # Alert Service can evaluate actual evidence.

        alert_input = {

            "reading_index": row_index,

            "scenario": investigation_report.get("scenario"),

            "status": investigation_report.get("status"),

            "investigation": investigation_report,

            "diagnosis": diagnosis_report,

            "confidence": confidence_report,

            "orchestrator_decision": workflow_decision

        }

        alert_result = generate_alert(alert_input)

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

            "status": investigation_report.get("status"),

            "investigation": investigation_report,

            "diagnosis": diagnosis_report,

            "confidence": confidence_report,

            "orchestrator_decision": workflow_decision,

            "review_rounds": review_rounds,

            "alert": alert_result,

            "agent_trace": agent_trace,

            "workflow_status": "Completed"

        }

        print("\n====================================")
        print("POWERGUARD AI WORKFLOW COMPLETED")
        print("====================================")

        return final_report
