# PowerGuard AI

**A simulated electrical-hazard monitoring and human-review prototype.**

PowerGuard AI processes virtual sensor readings, detects possible electrical
hazards, and coordinates evidence-bounded AI analysis. For eligible cases, it
persists a remediation recommendation and risk assessment for review by an
authorized officer.

> **Safety and scope:** Readings are simulated. Root causes are hypotheses,
> not confirmed physical faults. Recommendations require qualified electrician
> review. Approval records professional review only; it does not execute
> electrical work. PowerGuard AI is a software prototype, not a certified
> electrical protection system.

## Problem and objectives

Electrical risks such as overheating, overload, leakage, and grounding
irregularities can develop over time. Threshold alerts can flag an abnormal
reading but may not organize the evidence, explain uncertainty, or provide a
reviewable record.

This prototype aims to:

- Detect possible hazards and developing trends from simulated readings.
- Keep sensor evidence traceable by stable reading identity.
- Coordinate investigation, diagnosis, and confidence assessment.
- Create a review-only recommendation and structured risk assessment only
  when the hazard evidence and confidence requirements are met.
- Require an authorized human decision and preserve decision/audit history.
- Maintain `NO_EXECUTION`: no physical actions or device-control commands.

## Level 2 capabilities

- **Evidence-bounded workflow:** normal readings remain silent; missing or
  invalid evidence is not treated as safe.
- **Stable identity and recovery:** sensor readings, workflow stages, reports,
  and proposals are associated with a stable source-reading ID. Retry and
  restart protections reduce duplicate processing and proposals.
- **Structured review package:** hazard, hypotheses, supporting evidence,
  recommendation, risk level, consequences, expected impact, validation
  approach, rollback considerations, uncertainty, and professional-review
  requirement.
- **Human approval and audit:** an authorized officer can approve for
  professional review, reject, or request revision. Rejection and revision
  require a reason. Decisions are immutable and append-only audit events record
  the actor, role, time, proposal, case, and stable reading.
- **Scoped dashboard:** customers see only records for their cases; only
  authorized officers/admins can assign cases or make decisions.
- **Five-second dashboard refresh:** reads new stored records using the
  existing dashboard refresh; it does not start a second monitor.

An officer-assigned case is required before proposal persistence. Assigning a
case after a reading has passed the monitor checkpoint does not replay that
reading.

## Architecture and workflow

```mermaid
flowchart LR
    S[Simulated sensor readings] --> H[Hazard and trend detection]
    H --> M[Monitor service<br/>stable identity and event lease]
    M --> O[Agent orchestrator]
    O --> I[Investigation Agent]
    I --> D[Diagnosis Agent]
    D --> C[Confidence Agent]
    C --> R[Remediation Planning Agent]
    R --> A[Risk and Impact Assessment]
    A --> P[Proposal persistence<br/>case + stable reading ID]
    P --> V[Authorized officer review]
    V --> X[Decision and append-only audit history]
    X --> UI[Level 2 dashboard]
    UI -. status and history .-> X
    V -. review only; NO_EXECUTION .-> N[No electrical actuation]
```

### Agent and component responsibilities

| Component | Responsibility |
|---|---|
| Hazard detection | Applies deterministic checks to the virtual sensor dataset and labels possible hazards/trends. |
| Monitor service | Validates readings, records stable identities, leases events, runs the workflow, and persists reports/checkpoints. |
| Investigation Agent | Summarizes sensor/trend evidence. Simulator scenario labels are excluded from Gemini prompts. |
| Diagnosis Agent | Uses investigation evidence to describe possible root-cause hypotheses; it does not confirm physical faults. |
| Confidence Agent | Evaluates evidence quality and consistency; low/insufficient confidence or escalation decisions prevent proposal generation. |
| Agent orchestrator | Runs agents in order, bounds follow-up, preserves completed stages for recovery, gates Level 2 generation, and coordinates persistence. |
| Remediation Planning Agent | Uses validated upstream evidence to prepare a professional-review recommendation. It cannot invent sensor measurements or authorize work. |
| Risk and Impact Assessment | Produces structured severity, potential consequences, unresolved risk, expected professional-review impact, confidence, and evidence limitations. |
| Approval service | Enforces backend role/authentication, case ownership, immutable proposal versions, decision rules, transactions, and append-only audit history. |
| Streamlit dashboard | Displays monitoring, proposals, review controls, status, and history. It does not execute remediation. |

The Level 2 planning gate requires a supported hazard, complete and matching
sensor evidence, successful upstream stages, accepted High or Moderate
confidence, and an assigned case. Invalid/normal/uncertain cases do not
produce a proposal. Gemini responses are validated before persistence.

## Risk assessment and human review

The risk package includes:

- Hazard severity and risk level.
- Potential consequences and risk if unresolved.
- Expected impact of qualified professional review.
- Diagnosis confidence and evidence limitations.
- Proposed validation approach and rollback considerations.

Approval states are `PENDING_REVIEW`,
`APPROVED_FOR_PROFESSIONAL_REVIEW`, `REJECTED`, and `REQUIRES_REVISION`.
`APPROVED_FOR_PROFESSIONAL_REVIEW` is not approval to perform electrical work.
A revision request finalizes the original proposal; a revised package is a new
version and must be reviewed again.

Only authenticated accounts already provisioned with the `officer` or `admin`
role can make decisions. Customer registration grants customer access only.
Officer/admin provisioning is an out-of-band administrative operation; there
is no public officer-registration route or default privileged account.

For a first administrator, the database owner should perform a one-time,
parameterized role update on a verified existing account while the application
is stopped. For subsequent officers, use the same restricted administrative
process. Do this only in the intended database, verify exactly one row changed,
and never place credentials in source code or logs. For example, in a
controlled maintenance tool:

```sql
BEGIN IMMEDIATE;
UPDATE users SET role = 'admin'
WHERE user_id = ? AND role = 'customer';
-- Verify exactly one intended row changed before committing.
COMMIT;
```

## Technology

- Python
- Streamlit
- Pandas and NumPy
- Plotly
- SQLite
- Google Gemini (`google-genai`)
- Pytest for automated tests

Install dependencies from `requirements.txt`; the development requirements
include the application dependencies plus pytest.

## Installation and configuration

Use Python 3.12 or later and a virtual environment.

```powershell
git clone https://github.com/nikhithach020/PowerGuard-AI.git
Set-Location PowerGuard-AI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

Copy `.env.example` to `.env` and set your own Gemini credential locally:

```powershell
Copy-Item .env.example .env
```

`GEMINI_API_KEY` is required when the monitor initializes Gemini-backed
agents. `GEMINI_MODEL` is optional and defaults to the model configured in the
agent code. Do not paste credentials into chat, screenshots, source code, or
Git. `.env` and Streamlit secrets are ignored by Git.

Automated tests mock Gemini and use temporary SQLite databases. They do not
require a live Gemini API key.

## Run the application

From the activated environment:

```powershell
streamlit run dashboard/app.py
```

Open the local URL printed by Streamlit, normally `http://localhost:8501`.
After an authenticated user enters the dashboard, the existing monitor service
starts automatically and reads `data/detected_hazards.csv`. Do not launch the
application against a database or report directory that must remain untouched.
The monitor can call Gemini for unprocessed hazardous readings when a valid
credential is configured.

The tracked CSVs are simulated prototype data. The helper scripts
`generate_data.py` and `detection/hazard_detection.py` write CSV files under
`data/`; run them only in a disposable copy if you need to regenerate the
dataset.

## Tests

```powershell
python -m pytest -v
git diff --check
```

The suite covers authentication, agent validation, normal/moderate/high
hazard paths, malformed evidence, persistence/recovery, approval authorization,
dashboard behavior, and end-to-end mocked workflows. Database-writing tests
use temporary SQLite files.

## Disposable demo procedure

Do not use the original project database or report history for a demonstration.
Use a disposable copy of the submitted source and exclude `.env`, virtual
environments, `data/powerguard.db`, `data/agent_reports.jsonl`, and
`data/monitor.log`. Do not copy API credentials into the copy.

1. Install the dependencies in the disposable copy and run the test suite.
   `tests/test_end_to_end_level2.py` exercises a Moderate and a High hazard
   through mocked agents, temporary persistence, dashboard rendering, and
   officer approval. `tests/test_dashboard_level2.py` covers rejection,
   revision, customer access, and audit display.
2. For the browser portion, use only a disposable database containing
   simulated readings, an existing customer, an authorized demo officer, and
   prepared pending proposals. Ensure the demo monitor checkpoint is complete
   before logging into the dashboard so it cannot reprocess readings or make
   Gemini requests. The current repository does not ship a database seeder;
   prepare this disposable state through the existing approval/monitor
   services or use the automated tests for the reproducible mocked workflow.
3. Log in as the officer and open **Level 2 Remediation & Approval Center**.
   Review the case/source IDs, sensor evidence, hypotheses, recommendation,
   risk/impact, validation and rollback fields, uncertainty, and
   `NO_EXECUTION`.
4. Approve one package for professional review. Use a separate pending
   package to demonstrate rejection or revision (each decision finalizes its
   proposal version). Verify the actor, timestamp, reason where required, and
   audit event.
5. Log in as the owning customer and confirm the proposal is read-only and
   decision controls are absent. Confirm a different customer cannot view the
   case.
6. Wait at least six seconds and verify the existing five-second refresh did
   not create duplicate proposals.

The dashboard starts the existing monitor on authenticated login. If there are
unprocessed hazardous readings, it may call Gemini; do not use a fake or
production credential as a substitute for a controlled mock. Approval never
executes remediation.

## Submission screen checklist

Useful genuine dashboard screens to capture in a disposable environment:

- Overview.
- Electrical Monitoring.
- AI Investigation Reports.
- Level 2 Remediation & Approval Center with a pending proposal.
- The risk/impact and validation/rollback sections of the proposal.
- Officer decision form and finalized approval/rejection status.
- Expanded decision and audit history.

No screenshots are included unless captured from a real disposable dashboard
session. Do not create or present fabricated results as screenshots.

## Persistence and recovery notes

- SQLite migrations are additive; existing records are preserved.
- Stable reading IDs and canonical evidence detect repeated or conflicting
  readings.
- Event claims use expiring leases and heartbeats; completed workflow stages
  can be reused after restart.
- Gemini can be called again if a process stops after receiving a response but
  before that stage result is committed.
- Legacy report history is preserved. Malformed JSONL entries are ignored
  safely by report loading.
- Alert generation is aggregate and idempotent per stable reading; conflicting
  classifications are surfaced rather than silently overwritten.

## Limitations and future scope

- Sensor data is simulated; the prototype is not connected to physical
  sensors.
- Root causes and risk levels are evidence-bounded hypotheses/assessments, not
  confirmed physical faults or certified predictions.
- Qualified electrician review is mandatory; the software performs no
  electrical actuation, switching, equipment configuration, or remediation.
- Checkpointed readings are not replayed when a case is assigned later.
- Gemini availability and output quality depend on external service behavior;
  invalid or incomplete responses are rejected or escalated.
- Threshold validation, real sensor integration, deployment hardening,
  multi-property/industrial use, and notification integrations are future
  work.

PowerGuard AI is a hackathon software prototype and must not be used as a
replacement for certified protection equipment, emergency response, or
qualified electrical inspection.
