
import os
import sys
import json
import subprocess
from pathlib import Path
from html import escape

import streamlit as st
import pandas as pd
import plotly.express as px
from streamlit_autorefresh import st_autorefresh
from dotenv import load_dotenv

# ==================================================
# PROJECT CONFIGURATION
# ==================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")
AI_API_KEY_CONFIGURED = bool(os.environ.get("GEMINI_API_KEY"))

from database.auth import register_user, authenticate_user
from database.alert_service import get_alert_history
from dashboard.early_warning import summarize_early_warnings
from dashboard.level2_center import render_level2_center
from dashboard.presentation import (
    count_alerts_by_severity,
    latest_sensor_state,
    parse_risk_flag,
    readings_in_last_24_hours,
    report_for_source_reading,
)
from monitoring.reading_identity import stable_reading_identity

DATA_PATH = PROJECT_ROOT / "data" / "detected_hazards.csv"
REPORT_PATH = PROJECT_ROOT / "data" / "agent_reports.jsonl"
LOG_PATH = PROJECT_ROOT / "data" / "monitor.log"
MONITOR_PATH = PROJECT_ROOT / "monitoring" / "monitor_service.py"


def display_alert_message(alert):
    message = str(alert.get("message") or alert.get("alert_type") or "No description recorded.")
    return message.replace(
        "AI analysis unavailable",
        "No AI report was recorded for this reading",
    )


st.set_page_config(
    page_title="PowerGuard AI",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ==================================================
# SAFETY OPERATIONS CENTER DESIGN
# ==================================================

st.markdown("""
<style>
.pg-brand { display:flex; align-items:center; gap:12px; margin:.25rem 0 1.25rem; }
.pg-brand-mark { display:grid; place-items:center; width:42px; height:42px; border-radius:13px; background:#2563EB; color:#fff; font-size:23px; font-weight:800; }
.pg-brand-title { color:#F8FAFC; font-size:18px; font-weight:800; letter-spacing:.03em; }
.pg-brand-subtitle { color:#B8C7DD; font-size:11px; letter-spacing:.11em; text-transform:uppercase; margin-top:2px; }
.pg-hero { position:relative; overflow:hidden; min-height:218px; padding:32px 36px; border-radius:22px; background:linear-gradient(112deg,#0B1B36 0%,#14233F 58%,#1E3A65 100%); color:#F8FAFC; box-shadow:0 12px 30px rgba(11,27,54,.16); }
.pg-hero-copy { position:relative; z-index:1; max-width:58%; }
.pg-hero-kicker { color:#93C5FD; font-size:12px; font-weight:700; letter-spacing:.14em; text-transform:uppercase; }
.pg-hero h2 { color:#fff !important; font-size:clamp(28px,3vw,42px); line-height:1.12; margin:.65rem 0 .45rem; }
.pg-hero p { color:#D7E4F6 !important; font-size:16px; margin:0; }
.pg-hero-art { position:absolute; right:0; bottom:0; width:48%; height:100%; opacity:.75; pointer-events:none; }
.pg-kpi { position:relative; min-height:138px; overflow:hidden; padding:18px 20px; border:1px solid #DCE5F1; border-radius:18px; background:#fff; box-shadow:0 5px 16px rgba(23,43,77,.05); }
.pg-kpi::before { position:absolute; inset:0 auto 0 0; width:5px; background:var(--pg-accent); content:""; }
.pg-kpi-top { display:flex; justify-content:space-between; align-items:center; color:#52627A; font-size:12px; font-weight:700; letter-spacing:.07em; text-transform:uppercase; }
.pg-kpi-icon { display:grid; place-items:center; width:34px; height:34px; border-radius:11px; background:var(--pg-soft); color:var(--pg-accent); font-size:18px; }
.pg-kpi-value { color:#172B4D; font-size:30px; font-weight:800; line-height:1.15; margin-top:13px; }
.pg-kpi-status { color:#52627A; font-size:12px; margin-top:5px; }
.pg-danger { overflow:hidden; border:1px solid #20385B; border-radius:20px; background:#14233F; color:#F8FAFC; box-shadow:0 12px 30px rgba(11,27,54,.15); }
.pg-danger-head { display:flex; align-items:center; gap:12px; padding:16px 21px; background:#991B1B; border-bottom:1px solid rgba(255,255,255,.12); }
.pg-danger.is-high .pg-danger-head { background:#C2410C; }
.pg-danger.is-moderate .pg-danger-head { background:#1D4ED8; }
.pg-danger.is-clear { border-color:#BBE7C7; background:#F0FDF4; color:#14532D; box-shadow:none; }
.pg-danger.is-clear .pg-danger-head { background:#DCFCE7; color:#14532D; border-bottom-color:#BBE7C7; }
.pg-danger.is-unknown { border-color:#FCD34D; background:#FFFBEB; color:#713F12; box-shadow:none; }
.pg-danger.is-unknown .pg-danger-head { background:#FEF3C7; color:#713F12; border-bottom-color:#FCD34D; }
.pg-danger-icon { font-size:23px; line-height:1; }
.pg-danger-title { font-size:15px; font-weight:900; letter-spacing:.09em; }
.pg-danger-body { padding:20px 22px 22px; }
.pg-danger-label { display:inline-flex; align-items:center; gap:7px; padding:5px 10px; border:1px solid rgba(255,255,255,.24); border-radius:999px; background:rgba(255,255,255,.09); font-size:12px; font-weight:800; letter-spacing:.03em; }
.pg-danger.is-clear .pg-danger-label,.pg-danger.is-unknown .pg-danger-label { border-color:currentColor; background:transparent; }
.pg-danger-description { color:inherit !important; font-size:17px; font-weight:700; margin:13px 0 16px; }
.pg-danger-facts { display:flex; flex-wrap:wrap; gap:8px 22px; color:inherit; font-size:13px; }
.pg-danger-facts strong { font-weight:800; }
.pg-section-heading { display:flex; align-items:center; justify-content:space-between; gap:1rem; margin:.4rem 0 .9rem; }
.pg-section-heading h3 { margin:0; color:#172B4D !important; font-size:18px; }
.pg-muted { color:#52627A !important; }
.pg-alert-row { border:1px solid #DCE5F1; border-left:4px solid var(--pg-accent); border-radius:13px; background:#fff; padding:12px 14px; margin-bottom:10px; }
.pg-alert-row strong { color:#172B4D; }
.pg-alert-meta { color:#52627A; font-size:12px; margin-top:5px; }
.pg-status-strip { display:flex; gap:10px; flex-wrap:wrap; margin:.35rem 0 1rem; }
.pg-status-chip { padding:7px 11px; border:1px solid #DCE5F1; border-radius:999px; background:#fff; color:#172B4D; font-size:12px; font-weight:700; }
.pg-status-chip.good { border-color:#BBE7C7; background:#F0FDF4; color:#166534; }
.pg-status-chip.warn { border-color:#FCD34D; background:#FFFBEB; color:#854D0E; }
.pg-status-chip.bad { border-color:#FECACA; background:#FEF2F2; color:#991B1B; }
.pg-tower { width:100%; height:100%; }
@media (max-width: 760px) {
    .pg-hero { min-height:190px; padding:24px; }
    .pg-hero-copy { max-width:78%; }
    .pg-hero-art { width:62%; opacity:.4; }
    .pg-kpi { min-height:124px; }
}
</style>
""", unsafe_allow_html=True)

# ==================================================
# SESSION STATE
# ==================================================

if "user" not in st.session_state:
    st.session_state.user = None

# ==================================================
# AUTHENTICATION
# ==================================================

def authentication_page():

    st.space("large")

    left, center, right = st.columns([1, 2, 1])

    with center:

        st.markdown(
            """
            <div class="pg-brand" style="justify-content:center">
                <div class="pg-brand-mark" aria-hidden="true">⚡</div>
                <div>
                    <div class="pg-brand-title" style="color:#172B4D">
                        POWERGUARD AI
                    </div>
                    <div class="pg-brand-subtitle" style="color:#52627A">
                        Safety Operations Center
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        st.caption("Simulated electrical hazard monitoring and human review")

        login_tab, register_tab = st.tabs(
            ["Login", "Create account"]
        )

        with login_tab:

            with st.form("login_form"):

                email = st.text_input(
                    "Email Address",
                    placeholder="name@example.com",
                )
                password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="Enter your password",
                )

                submitted = st.form_submit_button(
                    "Login to PowerGuard AI",
                    type="primary",
                    width="stretch",
                )

                if submitted:

                    if not email.strip() or not password:
                        st.error("Enter email and password.")

                    else:

                        user = authenticate_user(email, password)

                        if user:
                            st.session_state.user = user
                            st.success("Login successful!")
                            st.rerun()

                        else:
                            st.error("Invalid email or password.")

        with register_tab:

            st.info(
                "New accounts receive customer access. "
                "Officer accounts require administrator authorization."
            )

            with st.form("registration_form"):

                full_name = st.text_input(
                    "Full Name",
                    placeholder="Your name",
                )
                new_email = st.text_input(
                    "Email Address",
                    placeholder="name@example.com",
                )
                new_password = st.text_input(
                    "Create Password",
                    type="password",
                    placeholder="At least 8 characters",
                )
                confirm_password = st.text_input(
                    "Confirm Password",
                    type="password",
                    placeholder="Enter the password again",
                )

                submitted = st.form_submit_button(
                    "Create Account",
                    type="primary",
                    width="stretch",
                )

                if submitted:

                    if not full_name.strip():
                        st.error("Enter your full name.")

                    elif not new_email.strip():
                        st.error("Enter your email.")

                    elif len(new_password) < 8:
                        st.error("Password must contain at least 8 characters.")

                    elif new_password != confirm_password:
                        st.error("Passwords do not match.")

                    else:

                        success, message = register_user(
                            full_name,
                            new_email,
                            new_password
                        )

                        if success:
                            st.success(message)
                            st.info("Please open the Login tab.")
                        else:
                            st.error(message)

        st.space("medium")
        st.caption(
            "Readings are simulated. Recommendations require qualified "
            "electrician review. Approval never executes electrical work."
        )


if st.session_state.user is None:
    authentication_page()
    st.stop()

current_user = st.session_state.user

# ==================================================
# AUTOMATIC MONITORING SERVICE
# ==================================================

@st.cache_resource
def get_monitor_manager():
    return {"process": None}


def ensure_monitoring_service():

    if not AI_API_KEY_CONFIGURED:
        return None

    manager = get_monitor_manager()
    process = manager["process"]

    if process is None or process.poll() is not None:

        if not MONITOR_PATH.exists():
            raise FileNotFoundError(
                "monitoring/monitor_service.py was not found."
            )

        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

        creation_flags = 0

        if sys.platform == "win32":
            creation_flags = subprocess.CREATE_NO_WINDOW

        with open(LOG_PATH, "a", encoding="utf-8") as log_file:

            process = subprocess.Popen(
                [sys.executable, str(MONITOR_PATH)],
                cwd=str(PROJECT_ROOT),
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=creation_flags
            )

        manager["process"] = process

    return manager["process"]


try:

    monitor_process = ensure_monitoring_service()

    if monitor_process is None:
        monitoring_status = "Monitoring stopped"
    elif monitor_process.poll() is None:
        monitoring_status = "Monitoring service running"
    else:
        monitoring_status = "Monitoring service stopped"

except Exception as error:

    monitor_process = None
    monitoring_status = "Monitoring service unavailable"
    st.error(f"Unable to start monitoring: {error}")

# ==================================================
# AUTOMATIC DASHBOARD REFRESH
# ==================================================

st_autorefresh(
    interval=5000,
    limit=None,
    key="powerguard_dashboard_refresh"
)

# ==================================================
# LATEST ALERT POP-UP
# ==================================================

alerts = []
latest_alert = None
database_available = False
database_error = None

try:

    alerts = get_alert_history(limit=500)
    latest_alert = alerts[0] if alerts else None
    database_available = True

    if "last_alert_id" not in st.session_state:

        # First dashboard load after login.
        # No alert means no notification.

        if latest_alert:

            alert_id = int(latest_alert["alert_id"])

            severity = str(
                latest_alert.get("severity", "Unknown")
            )

            alert_type = latest_alert.get(
                "alert_type",
                "Electrical Alert"
            )

            message = display_alert_message(latest_alert)

            if severity == "Critical":

                st.toast(
                    f"CRITICAL ALERT: {alert_type}",
                    icon="🚨"
                )

                st.error(
                    f"🚨 CRITICAL ELECTRICAL ALERT\n\n"
                    f"**{alert_type}**\n\n{message}"
                )

            elif severity == "High":

                st.toast(
                    f"HIGH ALERT: {alert_type}",
                    icon="⚠️"
                )

                st.error(
                    f"⚠️ HIGH ELECTRICAL ALERT\n\n"
                    f"**{alert_type}**\n\n{message}"
                )

            elif severity == "Moderate":

                st.toast(
                    f"DEVELOPING RISK: {alert_type}",
                    icon="⚠️"
                )

                st.warning(
                    f"⚠️ DEVELOPING ELECTRICAL RISK\n\n"
                    f"**{alert_type}**\n\n{message}"
                )

            st.session_state.last_alert_id = alert_id

        else:

            # No problem: remain silent.
            st.session_state.last_alert_id = 0

    else:

        # Check for a newly generated alert.

        if latest_alert:

            latest_id = int(latest_alert["alert_id"])

            if latest_id > int(
                st.session_state.last_alert_id
            ):

                severity = str(
                    latest_alert.get("severity", "Unknown")
                )

                alert_type = latest_alert.get(
                    "alert_type",
                    "Electrical Alert"
                )

                message = display_alert_message(latest_alert)

                if severity == "Critical":

                    st.toast(
                        f"NEW CRITICAL ALERT: {alert_type}",
                        icon="🚨"
                    )

                    st.error(
                        f"🚨 NEW CRITICAL ELECTRICAL ALERT\n\n"
                        f"**{alert_type}**\n\n{message}"
                    )

                elif severity == "High":

                    st.toast(
                        f"NEW HIGH ALERT: {alert_type}",
                        icon="⚠️"
                    )

                    st.error(
                        f"⚠️ NEW HIGH ELECTRICAL ALERT\n\n"
                        f"**{alert_type}**\n\n{message}"
                    )

                elif severity == "Moderate":

                    st.toast(
                        f"NEW DEVELOPING RISK: {alert_type}",
                        icon="⚠️"
                    )

                    st.warning(
                        f"⚠️ NEW DEVELOPING ELECTRICAL RISK\n\n"
                        f"**{alert_type}**\n\n{message}"
                    )

                st.session_state.last_alert_id = latest_id

except Exception as error:

    alerts = []
    latest_alert = None
    database_available = False
    database_error = str(error)
    st.error(f"Unable to check electrical alerts: {error}")

# ==================================================
# DATA LOADING
# ==================================================

@st.cache_data(ttl=5)
def load_data():

    data = pd.read_csv(DATA_PATH)

    if "timestamp" in data.columns:
        data["timestamp"] = pd.to_datetime(
            data["timestamp"],
            errors="coerce"
        )
        data = data.sort_values("timestamp")
    return data.reset_index(drop=True)


try:

    if not DATA_PATH.exists():
        df = pd.DataFrame()
        st.warning("Detected hazard dataset not found; sensor views are unavailable.")
    else:
        df = load_data()

except Exception as error:

    st.error(f"Unable to load electrical data: {error}")
    df = pd.DataFrame()

# ==================================================
# REPORT LOADING
# ==================================================

def load_agent_reports():

    reports = []

    if not REPORT_PATH.exists():
        return reports

    try:

        with open(REPORT_PATH, "r", encoding="utf-8") as file:

            for line in file:

                line = line.strip()

                if not line:
                    continue

                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if (
                    not isinstance(record, dict)
                    or not isinstance(record.get("report"), dict)
                ):
                    continue

                reports.append(record)

    except Exception:
        return reports

    return reports


reports = load_agent_reports()
HAS_SAVED_AI_REPORTS = bool(reports)
NO_REPORT_STATUS = (
    "No report recorded for this reading"
    if HAS_SAVED_AI_REPORTS
    else (
        "AI analysis unavailable"
        if not AI_API_KEY_CONFIGURED
        else "No matching report"
    )
)

latest_record = reports[-1] if reports else None

latest_report = (
    latest_record.get("report", {})
    if latest_record else {}
)
if not isinstance(latest_report, dict):
    latest_report = {}

latest_reading, latest_sensor_state_name = latest_sensor_state(df)
alert_severity_counts = count_alerts_by_severity(alerts)

# ==================================================
# HELPER FUNCTIONS
# ==================================================

def metric_card(title, value, status, severity, icon):
    accents = {
        "critical": ("#DC2626", "#FEF2F2"),
        "high": ("#F97316", "#FFF7ED"),
        "moderate": ("#2563EB", "#EFF6FF"),
        "healthy": ("#16A34A", "#F0FDF4"),
        "neutral": ("#52627A", "#F1F5F9"),
    }
    accent, soft = accents[severity]

    st.markdown(
        f"""
        <section class="pg-kpi" style="--pg-accent:{accent};--pg-soft:{soft}"
                 aria-label="{escape(str(title))}: {escape(str(value))}">
            <div class="pg-kpi-top">
                <span>{escape(str(title))}</span>
                <span class="pg-kpi-icon" aria-hidden="true">{escape(icon)}</span>
            </div>
            <div class="pg-kpi-value">{escape(str(value))}</div>
            <div class="pg-kpi-status">{escape(str(status))}</div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def display_value(value, unit=""):
    if value is None:
        return "Not available"
    try:
        if pd.isna(value):
            return "Not available"
    except (TypeError, ValueError):
        return "Not available"
    if isinstance(value, (int, float)):
        return f"{value:g}{unit}"
    text = str(value).strip()
    return f"{text}{unit}" if text else "Not available"


def source_id_for_reading(reading):
    if reading is None:
        return None
    try:
        identity = stable_reading_identity(reading, DATA_PATH.name)
    except (TypeError, ValueError):
        return None
    return identity.get("source_reading_id")


def alert_for_reading(reading, source_reading_id):
    if reading is None:
        return None
    reading_id = reading.get("reading_id")
    for alert in alerts:
        if not isinstance(alert, dict):
            continue
        alert_source_id = alert.get("source_reading_id")
        if source_reading_id and alert_source_id == source_reading_id:
            return alert
        if alert_source_id:
            continue
        if (
            reading_id is not None
            and str(alert.get("reading_id")) == str(reading_id)
        ):
            return alert
    return None


def sensor_rows_for_alert(alert):
    source_reading_id = alert.get("source_reading_id")
    if source_reading_id:
        matching_indexes = [
            index
            for index, reading in df.iterrows()
            if source_id_for_reading(reading) == source_reading_id
        ]
        return df.loc[matching_indexes]

    if "reading_id" not in df.columns:
        return df.iloc[0:0]
    return df[df["reading_id"].astype(str) == str(alert.get("reading_id"))]


def set_navigation(page_name):
    st.session_state["navigation"] = page_name


def render_danger_panel(
    state,
    severity,
    description,
    reading,
    investigation_status,
):
    state_classes = {
        "Critical": "is-critical",
        "High": "is-high",
        "Moderate": "is-moderate",
        "clear": "is-clear",
        "unknown": "is-unknown",
    }
    panel_class = state_classes.get(severity, "is-unknown")
    if state == "clear":
        panel_class = "is-clear"
        heading = "NO HAZARD FLAGS IN LATEST READING"
        label = "Latest sensor state: clear"
        icon = "✓"
    elif state == "unavailable":
        panel_class = "is-unknown"
        heading = "SENSOR DATA UNAVAILABLE"
        label = "System state not verified"
        icon = "!"
    elif state == "indeterminate":
        panel_class = "is-unknown"
        heading = "SENSOR STATE INDETERMINATE"
        label = "Risk evidence incomplete"
        icon = "!"
    else:
        heading = "DANGER ALERT CENTER"
        label = (
            f"{severity} Risk Detected"
            if severity in {"Critical", "High", "Moderate"}
            else "Hazard indicator detected — severity not classified"
        )
        icon = "⚠"

    temperature = (
        display_value(reading.get("temperature"), " °C")
        if reading is not None
        else "Not available"
    )
    current = (
        display_value(reading.get("current"), " A")
        if reading is not None
        else "Not available"
    )
    timestamp = (
        display_value(reading.get("timestamp"))
        if reading is not None
        else "Not available"
    )
    aria_label = escape(f"{heading}. {label}. {description}")

    st.markdown(
        f"""
        <section class="pg-danger {panel_class}" aria-label="{aria_label}">
            <div class="pg-danger-head">
                <span class="pg-danger-icon" aria-hidden="true">{icon}</span>
                <span class="pg-danger-title">{escape(heading)}</span>
            </div>
            <div class="pg-danger-body">
                <span class="pg-danger-label">{escape(label)}</span>
                <p class="pg-danger-description">{escape(str(description))}</p>
                <div class="pg-danger-facts">
                    <span><strong>Temperature</strong> {escape(temperature)}</span>
                    <span><strong>Current</strong> {escape(current)}</span>
                    <span><strong>Timestamp</strong> {escape(timestamp)}</span>
                    <span><strong>AI investigation</strong> {escape(str(investigation_status))}</span>
                </div>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def show_root_cause_report(report):

    if not isinstance(report, dict) or not report:
        st.info("No AI root cause report is available yet.")
        return

    investigation = report.get("investigation")
    diagnosis = report.get("diagnosis")
    confidence = report.get("confidence")
    alert = report.get("alert")
    investigation = investigation if isinstance(investigation, dict) else {}
    diagnosis = diagnosis if isinstance(diagnosis, dict) else {}
    confidence = confidence if isinstance(confidence, dict) else {}
    alert = alert if isinstance(alert, dict) else {}

    possible_causes = diagnosis.get(
        "possible_causes",
        diagnosis.get("possible_root_cause", []),
    )
    evidence = diagnosis.get("supporting_evidence", [])

    recommendation = diagnosis.get(
        "recommendation",
        "No recommendation was recorded."
    )

    if not isinstance(possible_causes, list):
        possible_causes = [str(possible_causes)]

    if not isinstance(evidence, list):
        evidence = [str(evidence)]

    status = report.get(
        "workflow_status",
        investigation.get("status", "Not recorded"),
    )
    severity = alert.get("severity", "Not recorded")

    st.markdown("### Investigation findings")

    source_reading_id = report.get(
        "source_reading_id",
        investigation.get("source_reading_id")
    )
    if source_reading_id:
        st.caption(f"Source reading ID: `{source_reading_id}`")

    first, second = st.columns(2)

    first.metric("Detected Issue", status)
    second.metric("Risk Severity", severity)

    st.markdown("#### Possible root-cause hypotheses")
    st.caption("Hypotheses are not confirmed physical faults.")

    if possible_causes:

        for cause in possible_causes:
            st.markdown(f"- {cause}")

    else:
        st.info("No possible root cause was identified.")

    st.markdown("#### Supporting Evidence")

    if evidence:

        for item in evidence:
            st.markdown(f"- {item}")

    else:
        st.info("No supporting evidence is available.")

    st.markdown("#### AI assessment")

    assessment = diagnosis.get(
        "gemini_diagnosis",
        investigation.get(
            "gemini_analysis",
            diagnosis.get(
                "status",
                "Assessment is not available."
            )
        )
    )

    st.write(assessment)

    if confidence:

        confidence_level = confidence.get(
            "confidence_level",
            "Not available"
        )

        st.caption(f"AI confidence assessment: {confidence_level}")

    st.markdown("#### Recommendation recorded in investigation")

    st.warning(recommendation)

    st.caption(
        "Possible causes are AI-generated hypotheses, not confirmed "
        "fault diagnoses. Sensor readings in this prototype are simulated."
    )


# ==================================================
# SIDEBAR
# ==================================================

st.sidebar.markdown(
    """
    <div class="pg-brand">
        <div class="pg-brand-mark" aria-hidden="true">⚡</div>
        <div>
            <div class="pg-brand-title">POWERGUARD AI</div>
            <div class="pg-brand-subtitle">Safety Operations Center</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

st.sidebar.markdown("#### Operator")
st.sidebar.write(current_user["full_name"])
st.sidebar.caption(current_user["email"])
st.sidebar.caption(f"Role: {current_user['role'].title()}")

if st.sidebar.button(
    "Log out",
    icon=":material/logout:",
    width="stretch",
):

    st.session_state.user = None

    if "last_alert_id" in st.session_state:
        del st.session_state["last_alert_id"]

    st.rerun()

page_labels = {
    "Overview": "◈  Overview",
    "Electrical Monitoring": "▥  Electrical Monitoring",
    "Early Warning Center": "⌁  Early Warning Center",
    "AI Investigation Reports": "◇  AI Investigation Reports",
    "Level 2 Remediation & Approval Center": "▤  Remediation & Approval Center",
    "Alert Center": "!  Alert Center",
    "Data Explorer": "▦  Data Explorer",
}

page = st.sidebar.radio(
    "Navigation",
    list(page_labels),
    format_func=page_labels.get,
    key="navigation",
)

st.sidebar.markdown("#### Monitoring status")
if monitoring_status == "Monitoring service running":
    st.sidebar.success("Monitor process active")
else:
    st.sidebar.warning("Monitoring stopped")
st.sidebar.caption("Simulated sensor playback · 5-second refresh")
st.sidebar.space("stretch")
st.sidebar.markdown(
    '<div class="pg-brand-subtitle">Electrical Safety — Our Priority</div>',
    unsafe_allow_html=True,
)

# ==================================================
# HEADER
# ==================================================

header_status, header_actions, header_profile = st.columns([1.2, 1, 1.3])
with header_status:
    if monitoring_status == "Monitoring service running":
        st.badge("Monitoring process active", icon=":material/sensors:", color="green")
    else:
        st.badge("Monitoring stopped", icon=":material/sensors_off:", color="orange")
with header_actions:
    st.button(
        f"Alerts · {len(alerts)}",
        icon=":material/notifications:",
        on_click=set_navigation,
        args=("Alert Center",),
        key="header_alerts",
    )
with header_profile:
    st.markdown(
        f"**{escape(str(current_user['full_name']))}**  \n"
        f"<span class='pg-muted'>{escape(str(current_user['role']).title())}</span>",
        unsafe_allow_html=True,
    )

if page == "Overview":
    st.markdown(
        """
        <section class="pg-hero" aria-label="Electrical Hazard Monitoring">
            <div class="pg-hero-copy">
                <div class="pg-hero-kicker">PowerGuard AI · Safety operations</div>
                <h2>Electrical Hazard Monitoring</h2>
                <p>Detect&nbsp; • &nbsp;Investigate&nbsp; • &nbsp;Prevent</p>
            </div>
            <svg class="pg-hero-art" viewBox="0 0 640 260" role="img"
                 aria-label="Illustrated high-voltage transmission tower">
                <g fill="none" stroke="#D7E4F6" stroke-opacity=".62"
                   stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M398 270 469 36 541 270M420 196h99M433 155h72M446 112h46M459 70h20"/>
                    <path d="m434 155-53-33h176l-44 33M420 196l-91-30h274l-81 30"/>
                    <path d="M469 36 386 260M469 36l98 224M433 155l86 41M505 155l-85 41"/>
                    <path d="M0 82c120 34 214 35 330 0M0 106c124 32 220 32 348 0M520 82c46 4 82 0 120-10"/>
                    <path d="M22 215h235M30 228h214" stroke-opacity=".22"/>
                </g>
            </svg>
        </section>
        """,
        unsafe_allow_html=True,
    )

# ==================================================
# PAGE 1: OVERVIEW
# ==================================================

if page == "Overview":

    severity_counts = alert_severity_counts
    alert_status = (
        "Stored alerts"
        if database_available
        else "Alert database unavailable"
    )
    if AI_API_KEY_CONFIGURED:
        ai_status_text = "Credential configured; API connectivity unverified"
    elif HAS_SAVED_AI_REPORTS:
        ai_status_text = (
            f"{len(reports)} saved AI reports available; new analysis stopped"
        )
    else:
        ai_status_text = "Gemini credential not configured; AI analysis unavailable"
    system_details = (
        f"Database: {'connected' if database_available else 'unavailable'} · "
        f"Monitor: {'active' if monitoring_status == 'Monitoring service running' else 'not running'} · "
        f"{ai_status_text}"
    )
    if not database_available or monitoring_status != "Monitoring service running":
        system_value = "CHECK"
        system_severity = "high"
    elif not AI_API_KEY_CONFIGURED:
        system_value = "AI UNAVAILABLE"
        system_severity = "high"
    else:
        system_value = "UNVERIFIED"
        system_severity = "neutral"

    metric_columns = st.columns(4)
    metric_values = (
        (
            "Critical alerts",
            severity_counts["Critical"] if database_available else "—",
            alert_status,
            "critical",
            "!",
        ),
        (
            "High alerts",
            severity_counts["High"] if database_available else "—",
            alert_status,
            "high",
            "▲",
        ),
        (
            "Moderate alerts",
            severity_counts["Moderate"] if database_available else "—",
            alert_status,
            "moderate",
            "●",
        ),
        ("System health", system_value, system_details, system_severity, "◉"),
    )
    for column, metric in zip(metric_columns, metric_values):
        with column:
            metric_card(*metric)

    source_reading_id = source_id_for_reading(latest_reading)
    associated_alert = alert_for_reading(latest_reading, source_reading_id)
    associated_report = report_for_source_reading(reports, source_reading_id)
    alert_severity = (
        str(associated_alert.get("severity", ""))
        if associated_alert
        else ""
    )
    if latest_sensor_state_name == "hazard":
        description = (
            display_alert_message(associated_alert)
            if associated_alert
            else latest_reading.get("warning_type")
        )
        if not description:
            reported_status = str(latest_reading.get("status", "")).strip()
            description = (
                reported_status
                if reported_status.casefold() not in {"", "normal", "safe"}
                else "A simulated sensor risk flag is present."
            )
        investigation_status = (
            associated_report.get("workflow_status") or "Report available"
            if associated_report
            else NO_REPORT_STATUS
        )
    elif latest_sensor_state_name == "clear":
        description = "The latest simulated reading has explicit false risk flags."
        investigation_status = "No active investigation for this reading"
    elif latest_sensor_state_name == "indeterminate":
        description = "One or more risk flags are missing or invalid."
        investigation_status = "Not verified"
    else:
        description = "Sensor readings are not available."
        investigation_status = "Not verified"

    st.markdown("### Danger alert center")
    render_danger_panel(
        latest_sensor_state_name,
        alert_severity,
        description,
        latest_reading,
        investigation_status,
    )

    action_columns = st.columns(3)
    action_columns[0].button(
        "View details",
        icon=":material/monitoring:",
        on_click=set_navigation,
        args=("Electrical Monitoring",),
        key="overview_view_details",
        width="stretch",
    )
    action_columns[1].button(
        "Open investigation report",
        icon=":material/article:",
        on_click=set_navigation,
        args=("AI Investigation Reports",),
        key="overview_open_investigation",
        width="stretch",
    )
    action_columns[2].button(
        "View remediation plan",
        icon=":material/assignment:",
        on_click=set_navigation,
        args=("Level 2 Remediation & Approval Center",),
        key="overview_view_remediation",
        width="stretch",
    )

    st.markdown("### System status")
    with st.container(border=True):
        status_columns = st.columns(4)
        if database_available:
            status_columns[0].badge(
                "Database connected",
                icon=":material/database:",
                color="green",
            )
        else:
            status_columns[0].badge(
                "Database unavailable",
                icon=":material/database_off:",
                color="red",
            )

        if monitoring_status == "Monitoring service running":
            status_columns[1].badge(
                "Monitor process active",
                icon=":material/sensors:",
                color="green",
            )
        else:
            status_columns[1].badge(
                "Monitoring stopped",
                icon=":material/sensors_off:",
                color="orange",
            )
        status_columns[2].badge(
            (
                "AI connectivity unverified"
                if AI_API_KEY_CONFIGURED
                else (
                    "Saved AI reports available"
                    if HAS_SAVED_AI_REPORTS
                    else "AI analysis unavailable"
                )
            ),
            icon=(
                ":material/help:"
                if AI_API_KEY_CONFIGURED
                else (
                    ":material/article:"
                    if HAS_SAVED_AI_REPORTS
                    else ":material/cloud_off:"
                )
            ),
            color="orange" if AI_API_KEY_CONFIGURED or HAS_SAVED_AI_REPORTS else "red",
        )
        if latest_sensor_state_name == "clear":
            status_columns[3].badge(
                "Latest flags valid",
                icon=":material/check_circle:",
                color="green",
            )
        elif latest_sensor_state_name == "hazard":
            status_columns[3].badge(
                "Hazard flag present",
                icon=":material/warning:",
                color="red",
            )
        else:
            status_columns[3].badge(
                "Sensor state unverified",
                icon=":material/help:",
                color="orange",
            )
        st.caption(
            "A running monitor process does not confirm Gemini connectivity. "
            "AI readiness is not tested by the dashboard."
        )

    st.markdown("### Electrical trends · last 24 hours")
    trend_df = readings_in_last_24_hours(df)
    recent_alert_column, trend_column = st.columns([1, 1.7])

    with trend_column:
        if trend_df.empty or "timestamp" not in trend_df.columns:
            st.info("Timestamped sensor readings are not available.")
        else:
            for parameter, unit in (
                ("voltage", "V"),
                ("current", "A"),
                ("temperature", "°C"),
            ):
                if parameter not in trend_df.columns:
                    st.caption(f"{parameter.title()} is unavailable in this dataset.")
                    continue
                figure = px.line(
                    trend_df,
                    x="timestamp",
                    y=parameter,
                    markers=True,
                    template="plotly_white",
                    labels={
                        "timestamp": "Recorded time",
                        parameter: f"{parameter.replace('_', ' ').title()} ({unit})",
                    },
                )
                figure.update_layout(
                    height=210,
                    margin=dict(l=8, r=8, t=18, b=8),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(
                    figure,
                    width="stretch",
                    alt=f"{parameter.replace('_', ' ').title()} trend over the latest 24 hours of available simulated readings",
                )

    with recent_alert_column:
        st.markdown("#### Recent alerts")
        if not database_available:
            st.warning("Recent alerts cannot be loaded because the database is unavailable.")
        elif not alerts:
            st.success("No persisted alerts are available.")
        else:
            for alert in alerts[:5]:
                severity = str(alert.get("severity", "Unknown"))
                accent = {
                    "Critical": "#DC2626",
                    "High": "#F97316",
                    "Moderate": "#2563EB",
                }.get(severity, "#52627A")
                message = display_alert_message(alert)
                report = report_for_source_reading(
                    reports,
                    alert.get("source_reading_id"),
                )
                investigation = (
                    report.get("workflow_status", "Report available")
                    if report
                    else NO_REPORT_STATUS
                )
                st.markdown(
                    f"""
                    <article class="pg-alert-row" style="--pg-accent:{accent}">
                        <strong>{escape(severity)} · {escape(str(alert.get('alert_type', 'Electrical alert')))}</strong>
                        <div>{escape(str(message))}</div>
                        <div class="pg-alert-meta">
                            {escape(str(alert.get('created_at', 'Time unavailable')))}
                            · Investigation: {escape(str(investigation))}
                        </div>
                    </article>
                    """,
                    unsafe_allow_html=True,
                )

    if latest_report:
        st.markdown("### Latest AI investigation")
        st.caption(
            f"Recorded: {latest_record.get('generated_at', 'Not available')}"
        )
        show_root_cause_report(latest_report)
    elif not reports:
        if AI_API_KEY_CONFIGURED:
            st.info("No investigation reports are available yet.")
        else:
            st.warning(
                "AI analysis is unavailable because GEMINI_API_KEY is not "
                "configured in this demo. Sensor-backed alerts do not include "
                "AI investigation, diagnosis, confidence, or remediation results."
            )

# ==================================================
# PAGE 2: ELECTRICAL MONITORING
# ==================================================

elif page == "Electrical Monitoring":

    st.subheader("Electrical monitoring")
    st.caption("Simulated sensor readings from the project dataset.")

    if latest_reading is None:
        st.info("No sensor readings are available.")
    else:
        latest_metrics = (
            ("Voltage", "voltage", "V"),
            ("Current", "current", "A"),
            ("Temperature", "temperature", "°C"),
            ("Leakage current", "leakage_current", "mA"),
        )
        metric_columns = st.columns(4)
        for column, (label, field, unit) in zip(metric_columns, latest_metrics):
            value = display_value(latest_reading.get(field), f" {unit}")
            column.metric(label, value)

        grounding = display_value(latest_reading.get("grounding_status"))
        detection_status = display_value(latest_reading.get("status"))
        st.markdown(
            '<div class="pg-status-strip">'
            f'<span class="pg-status-chip">Grounding: {escape(grounding)}</span>'
            f'<span class="pg-status-chip">Detection: {escape(detection_status)}</span>'
            f'<span class="pg-status-chip">Latest risk flags: {escape(latest_sensor_state_name.title())}</span>'
            "</div>",
            unsafe_allow_html=True,
        )

    st.markdown("### Electrical parameter trends")
    trend_parameters = [
        ("voltage", "Voltage", "V"),
        ("current", "Current", "A"),
        ("temperature", "Temperature", "°C"),
        ("leakage_current", "Leakage current", "mA"),
    ]
    available_parameters = [
        option for option in trend_parameters
        if option[0] in df.columns and "timestamp" in df.columns
    ]
    if df.empty or not available_parameters:
        st.info("Timestamped electrical trend data is unavailable.")
    else:
        trend_columns = st.columns(2)
        for index, (field, label, unit) in enumerate(available_parameters):
            chart_data = df[["timestamp", field]].copy()
            chart_data[field] = pd.to_numeric(chart_data[field], errors="coerce")
            chart_data = chart_data.dropna(subset=["timestamp", field])
            if chart_data.empty:
                continue
            figure = px.line(
                chart_data,
                x="timestamp",
                y=field,
                markers=True,
                template="plotly_white",
                labels={"timestamp": "Recorded time", field: f"{label} ({unit})"},
            )
            figure.update_layout(
                height=300,
                margin=dict(l=8, r=8, t=18, b=8),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
            )
            trend_columns[index % 2].plotly_chart(
                figure,
                width="stretch",
                alt=f"{label} across recorded simulated sensor readings",
            )

    if not df.empty:
        st.markdown("### Recorded sensor readings")
        st.dataframe(
            df.tail(100).rename(
                columns={
                    "reading_id": "Reading ID",
                    "timestamp": "Recorded at",
                    "voltage": "Voltage (V)",
                    "current": "Current (A)",
                    "temperature": "Temperature (°C)",
                    "leakage_current": "Leakage current (mA)",
                    "grounding_status": "Grounding status",
                    "status": "Detection status",
                }
            ),
            width="stretch",
            hide_index=True,
            alt="Most recent simulated sensor readings with electrical measurements and risk flags",
        )

# ==================================================
# PAGE 3: EARLY WARNING CENTER
# ==================================================

elif page == "Early Warning Center":

    st.subheader("Early warning center")
    early_df, developing_fire, developing_shock = summarize_early_warnings(df)
    warning_metrics = st.columns(4)
    warning_metric_values = (
        (
            "Critical alerts",
            alert_severity_counts["Critical"] if database_available else "—",
            "Stored alerts",
            "critical",
            "!",
        ),
        (
            "High alerts",
            alert_severity_counts["High"] if database_available else "—",
            "Stored alerts",
            "high",
            "▲",
        ),
        (
            "Moderate alerts",
            alert_severity_counts["Moderate"] if database_available else "—",
            "Stored alerts",
            "moderate",
            "●",
        ),
        (
            "Trend warnings",
            len(early_df),
            f"Fire trend signals: {developing_fire} · Leakage trend signals: {developing_shock}",
            "neutral",
            "⌁",
        ),
    )
    for column, metric in zip(warning_metrics, warning_metric_values):
        with column:
            metric_card(*metric)
    st.markdown("### Sensor-backed early warnings")
    if early_df.empty:
        if df.empty:
            st.info("Sensor data is unavailable.")
        else:
            st.success("No explicit early-warning flags were found in the dataset.")
    else:
        warning_records = []
        for _, reading in early_df.iterrows():
            source_id = source_id_for_reading(reading)
            related_alert = alert_for_reading(reading, source_id)
            related_report = report_for_source_reading(reports, source_id)
            warning_records.append({
                "Reading ID": reading.get("reading_id"),
                "Timestamp": reading.get("timestamp"),
                "Hazard indicator": reading.get("warning_type", reading.get("status")),
                "Severity": (
                    related_alert.get("severity", "Not classified")
                    if related_alert
                    else "Not classified"
                ),
                "Temperature (°C)": reading.get("temperature"),
                "Current (A)": reading.get("current"),
                "Leakage current (mA)": reading.get("leakage_current"),
                "Sensor evidence": reading.get("trend_evidence", "Not recorded"),
                "Investigation": (
                    related_report.get("workflow_status", "No report recorded")
                    if related_report
                    else NO_REPORT_STATUS
                ),
            })
        st.dataframe(
            pd.DataFrame(warning_records),
            width="stretch",
            hide_index=True,
            alt="Sensor readings with explicit early-warning flags, recorded evidence, and investigation status",
        )
    if database_available and alerts:
        st.markdown("### Persisted severity-classified hazards")
        st.caption("Severity labels below are sourced from stored alert records.")
        for alert in alerts[:10]:
            severity = str(alert.get("severity", "Unknown"))
            accent = {
                "Critical": "#DC2626",
                "High": "#F97316",
                "Moderate": "#2563EB",
            }.get(severity, "#52627A")
            st.markdown(
                f"""
                <article class="pg-alert-row" style="--pg-accent:{accent}">
                    <strong>{escape(severity)} · {escape(str(alert.get('alert_type', 'Electrical alert')))}</strong>
                    <div>{escape(display_alert_message(alert))}</div>
                    <div class="pg-alert-meta">
                        {escape(str(alert.get('created_at', 'Time unavailable')))}
                        · Investigation: {escape(NO_REPORT_STATUS)}
                    </div>
                </article>
                """,
                unsafe_allow_html=True,
            )

# ==================================================
# PAGE 4: AI INVESTIGATION REPORTS
# ==================================================

elif page == "AI Investigation Reports":

    st.subheader("AI investigation reports")
    st.caption(
        "Root causes are evidence-based hypotheses, not confirmed physical faults. "
        "Sensor readings are simulated."
    )
    if not reports:
        if AI_API_KEY_CONFIGURED:
            st.info("No AI investigation reports have been saved yet.")
        else:
            st.warning(
                "AI analysis is unavailable because GEMINI_API_KEY is not "
                "configured in this demo. Sensor evidence and detector-backed "
                "alerts remain available; no AI conclusions or confidence "
                "scores have been generated."
            )
    else:
        st.metric("Stored report records", len(reports))
        for index, record in enumerate(reversed(reports), start=1):
            report = record.get("report", {})
            if not isinstance(report, dict):
                continue
            generated_at = record.get("generated_at", "Time unavailable")
            workflow_status = report.get(
                "workflow_status",
                report.get("orchestrator_decision", "Status not recorded"),
            )
            source_id = report.get("source_reading_id")
            with st.container(border=True):
                report_header, report_state = st.columns([3, 1])
                report_header.markdown(f"### Investigation {index}")
                report_header.caption(
                    f"Stable reading ID: {source_id or 'Not available'}"
                )
                report_state.badge(
                    str(workflow_status),
                    icon=":material/assignment_turned_in:",
                    color=(
                        "green"
                        if str(report.get("workflow_status", "")).casefold()
                        in {"completed", "success"}
                        else "orange"
                    ),
                )
                st.caption(f"Recorded: {generated_at}")
                show_root_cause_report(report)

# ==================================================
# PAGE 5: LEVEL 2 REMEDIATION AND APPROVAL CENTER
# ==================================================

elif page == "Level 2 Remediation & Approval Center":

    render_level2_center(current_user, reports)

# ==================================================
# PAGE 6: DATA EXPLORER
# ==================================================

elif page == "Data Explorer":

    st.subheader("Data explorer")
    st.caption("Search and filter the existing simulated sensor dataset.")
    if df.empty:
        st.info("No electrical readings are available.")
    else:
        filter_columns = st.columns([1.2, 2])
        statuses = (
            ["All"] + sorted(df["status"].dropna().astype(str).unique().tolist())
            if "status" in df.columns
            else ["All"]
        )
        selected_status = filter_columns[0].selectbox(
            "Detection status",
            statuses,
            key="explorer_status",
        )
        search_query = filter_columns[1].text_input(
            "Search readings",
            type="search",
            placeholder="Search any displayed field",
            key="explorer_search",
        )
        filtered = df.copy()
        if selected_status != "All" and "status" in filtered.columns:
            filtered = filtered[
                filtered["status"].astype(str) == selected_status
            ]
        if search_query.strip():
            query_mask = filtered.astype(str).apply(
                lambda column: column.str.contains(
                    search_query.strip(),
                    case=False,
                    regex=False,
                    na=False,
                )
            ).any(axis=1)
            filtered = filtered[query_mask]

        st.metric("Matching readings", len(filtered))
        readable = filtered.rename(
            columns={
                "reading_id": "Reading ID",
                "timestamp": "Recorded at",
                "voltage": "Voltage (V)",
                "current": "Current (A)",
                "temperature": "Temperature (°C)",
                "leakage_current": "Leakage current (mA)",
                "grounding_status": "Grounding status",
                "shock_risk": "Shock risk flag",
                "fire_risk": "Fire risk flag",
                "early_warning": "Early warning flag",
                "status": "Detection status",
                "warning_type": "Warning type",
            }
        )
        st.dataframe(
            readable,
            width="stretch",
            hide_index=True,
            alt="Filtered simulated electrical sensor readings",
        )
        st.download_button(
            "Download filtered CSV",
            data=filtered.to_csv(index=False).encode("utf-8"),
            file_name="powerguard_electrical_data.csv",
            mime="text/csv",
            icon=":material/download:",
        )

# ==================================================
# PAGE 7: ALERT CENTER
# ==================================================

elif page == "Alert Center":

    st.subheader("Alert center")
    st.caption("Persisted software alerts generated from simulated sensor readings.")
    if not database_available:
        st.error(f"Alert history unavailable: {database_error or 'database connection failed'}")
    elif not alerts:
        st.success("No alerts have been generated.")
    else:
        alert_filter = st.selectbox(
            "Filter by severity",
            ["All", "Critical", "High", "Moderate"],
            key="alert_severity_filter",
        )
        filtered_alerts = [
            alert for alert in alerts
            if alert_filter == "All"
            or str(alert.get("severity", "")) == alert_filter
        ]
        counts = count_alerts_by_severity(alerts)
        alert_metrics = st.columns(4)
        alert_metrics[0].metric("Stored alerts shown", len(alerts))
        alert_metrics[1].metric("Critical", counts["Critical"])
        alert_metrics[2].metric("High", counts["High"])
        alert_metrics[3].metric("Moderate", counts["Moderate"])

        if not filtered_alerts:
            st.info("No stored alerts match this severity filter.")
        sensor_by_source_id = {}
        sensor_by_reading_id = {}
        for _, reading in df.iterrows():
            reading_id = reading.get("reading_id")
            if reading_id is not None and not pd.isna(reading_id):
                sensor_by_reading_id[str(reading_id)] = reading
            reading_source_id = source_id_for_reading(reading)
            if reading_source_id:
                sensor_by_source_id[reading_source_id] = reading

        alert_rows = []
        for alert in filtered_alerts:
            source_id = alert.get("source_reading_id")
            related_report = report_for_source_reading(reports, source_id)
            investigation_status = (
                related_report.get("workflow_status", "Report available")
                if related_report
                else NO_REPORT_STATUS
            )
            sensor = sensor_by_source_id.get(source_id)
            if sensor is None and not source_id:
                sensor = sensor_by_reading_id.get(str(alert.get("reading_id")))
            sensor = (
                sensor
                if sensor is not None
                else pd.Series(dtype="object")
            )
            report_confidence = (
                related_report.get("confidence", {})
                if related_report
                else {}
            )
            if not isinstance(report_confidence, dict):
                report_confidence = {}
            sensor_evidence = [
                str(sensor.get(field)).strip()
                for field in ("findings", "trend_evidence")
                if sensor.get(field) is not None
                and not pd.isna(sensor.get(field))
                and str(sensor.get(field)).strip()
            ]
            alert_rows.append({
                "Alert ID": alert.get("alert_id"),
                "Reading ID": alert.get("reading_id") or sensor.get("reading_id"),
                "Sensor timestamp": sensor.get("timestamp"),
                "Alert created at": alert.get("created_at"),
                "Severity": alert.get("severity", "Unknown"),
                "Alert type": alert.get("alert_type", "Electrical alert"),
                "Description": display_alert_message(alert),
                "Sensor evidence": " · ".join(sensor_evidence) or "Not available",
                "Temperature (°C)": sensor.get("temperature"),
                "Current (A)": sensor.get("current"),
                "Leakage current (mA)": sensor.get("leakage_current"),
                "Grounding": sensor.get("grounding_status"),
                "Investigation status": investigation_status,
                "AI confidence": report_confidence.get(
                    "confidence_level",
                    (
                        "Unavailable"
                        if not AI_API_KEY_CONFIGURED and not HAS_SAVED_AI_REPORTS
                        else "Not recorded for this reading"
                    ),
                ),
                "Stable reading ID": source_id or "Legacy/unlinked",
            })
        if filtered_alerts:
            st.dataframe(
                pd.DataFrame(alert_rows),
                width="stretch",
                hide_index=True,
                alt="Persisted simulated electrical alerts with linked sensor evidence, severity, timestamps, investigation status, and AI confidence when available",
            )
        st.download_button(
            "Download alert history",
            data=pd.DataFrame(alert_rows).to_csv(index=False).encode("utf-8"),
            file_name="powerguard_alert_history.csv",
            mime="text/csv",
            icon=":material/download:",
        )

# ==================================================
# FOOTER
# ==================================================

st.divider()

st.markdown("""
<div class="footer">
    ⚡ POWERGUARD AI<br>
    Agentic Electrical Safety Intelligence Prototype<br>
    Simulated readings | Not connected to physical sensors<br>
    Not a certified electrical protection system
</div>
""", unsafe_allow_html=True)
