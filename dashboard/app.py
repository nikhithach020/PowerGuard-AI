
import sys
import json
import subprocess
from pathlib import Path
from html import escape

import streamlit as st
import pandas as pd
import plotly.express as px
from streamlit_autorefresh import st_autorefresh

# ==================================================
# PROJECT CONFIGURATION
# ==================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from database.auth import register_user, authenticate_user
from database.alert_service import get_alert_history

DATA_PATH = PROJECT_ROOT / "data" / "detected_hazards.csv"
REPORT_PATH = PROJECT_ROOT / "data" / "agent_reports.jsonl"
LOG_PATH = PROJECT_ROOT / "data" / "monitor.log"
MONITOR_PATH = PROJECT_ROOT / "monitoring" / "monitor_service.py"

st.set_page_config(
    page_title="PowerGuard AI",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ==================================================
# DESIGN
# ==================================================

st.markdown("""
<style>
.stApp {
    background: linear-gradient(135deg,#080B25,#171044 48%,#071B35);
    color: white;
}
[data-testid="stSidebar"] {
    background: linear-gradient(180deg,#32105D,#171044,#081B3D);
    border-right: 2px solid #7548E8;
}
h1 { color:#62E8FF !important; font-weight:900 !important; }
h2 { color:#D8B4FE !important; }
h3 { color:#67E8F9 !important; }
p, label { color:#DCE5FF !important; }

.metric-card {
    padding:22px;
    border-radius:16px;
    min-height:120px;
    border:1px solid rgba(255,255,255,.2);
    margin-bottom:12px;
}
.card-blue { background:linear-gradient(135deg,#123C9A,#087CFF); }
.card-purple { background:linear-gradient(135deg,#541A9C,#9B4DFF); }
.card-pink { background:linear-gradient(135deg,#971B65,#EC4899); }
.card-orange { background:linear-gradient(135deg,#A13D12,#F97316); }

.metric-title {
    font-size:13px;
    font-weight:800;
    letter-spacing:1px;
}
.metric-value {
    color:white;
    font-size:32px;
    font-weight:900;
    margin-top:10px;
}
.section-card {
    background:linear-gradient(135deg,#21194F,#102D52);
    padding:20px;
    border-radius:16px;
    border:1px solid #7654D6;
    margin-bottom:15px;
}
.footer {
    text-align:center;
    color:#A5B4FC;
    padding:20px;
    font-size:13px;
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

    st.markdown("<br><br>", unsafe_allow_html=True)

    left, center, right = st.columns([1, 2, 1])

    with center:

        st.markdown(
            "<h1 style='text-align:center'>⚡ POWERGUARD AI</h1>",
            unsafe_allow_html=True
        )

        st.markdown(
            "<h3 style='text-align:center'>"
            "Intelligent Electrical Safety Platform"
            "</h3>",
            unsafe_allow_html=True
        )

        login_tab, register_tab = st.tabs(
            ["🔐 Login", "📝 Create Account"]
        )

        with login_tab:

            with st.form("login_form"):

                email = st.text_input("Email Address")
                password = st.text_input(
                    "Password",
                    type="password"
                )

                submitted = st.form_submit_button(
                    "Login to PowerGuard AI",
                    use_container_width=True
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

                full_name = st.text_input("Full Name")
                new_email = st.text_input("Email Address")
                new_password = st.text_input(
                    "Create Password",
                    type="password"
                )
                confirm_password = st.text_input(
                    "Confirm Password",
                    type="password"
                )

                submitted = st.form_submit_button(
                    "Create Account",
                    use_container_width=True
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

        st.divider()
        st.caption(
            "PowerGuard AI | Electrical Safety Intelligence Prototype"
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

    if monitor_process.poll() is None:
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

try:

    latest_alerts = get_alert_history(limit=1)

    latest_alert = (
        latest_alerts[0]
        if latest_alerts
        else None
    )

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

            message = latest_alert.get(
                "message",
                "An electrical risk was detected."
            )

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

                message = latest_alert.get(
                    "message",
                    "An electrical risk was detected."
                )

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

    return data.sort_values(
        "timestamp"
    ).reset_index(drop=True)


try:

    if not DATA_PATH.exists():
        st.error("Detected hazard dataset not found.")
        st.stop()

    df = load_data()

except Exception as error:

    st.error(f"Unable to load electrical data: {error}")
    st.stop()


if df.empty:
    st.error("No electrical readings are available.")
    st.stop()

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
                    reports.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    except Exception:
        return reports

    return reports


reports = load_agent_reports()

latest_record = reports[-1] if reports else None

latest_report = (
    latest_record.get("report", {})
    if latest_record else {}
)

# ==================================================
# HELPER FUNCTIONS
# ==================================================

def metric_card(title, value, colour):

    st.markdown(
        f"""
        <div class="metric-card {colour}">
            <div class="metric-title">{escape(str(title))}</div>
            <div class="metric-value">{escape(str(value))}</div>
        </div>
        """,
        unsafe_allow_html=True
    )


def show_root_cause_report(report):

    if not report:
        st.info("No AI root cause report is available yet.")
        return

    investigation = report.get("investigation", {}) or {}
    diagnosis = report.get("diagnosis", {}) or {}
    confidence = report.get("confidence", {}) or {}
    alert = report.get("alert", {}) or {}

    possible_causes = diagnosis.get("possible_causes", [])
    evidence = diagnosis.get("supporting_evidence", [])

    recommendation = diagnosis.get(
        "recommendation",
        "Arrange inspection by a qualified electrician."
    )

    if not isinstance(possible_causes, list):
        possible_causes = [str(possible_causes)]

    if not isinstance(evidence, list):
        evidence = [str(evidence)]

    status = investigation.get(
        "status",
        "Electrical risk assessment"
    )

    severity = (
        alert.get("severity", "Under assessment")
        if isinstance(alert, dict)
        else "Under assessment"
    )

    st.markdown("### 🔍 AI ROOT CAUSE REPORT")

    first, second = st.columns(2)

    first.metric("Detected Issue", status)
    second.metric("Risk Severity", severity)

    st.divider()

    st.markdown("#### Possible Root Cause")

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

    st.divider()

    st.markdown("#### AI Assessment")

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

    st.markdown("#### Recommended Action")

    st.warning(recommendation)

    st.caption(
        "Possible causes are AI-generated hypotheses, not confirmed "
        "fault diagnoses. Sensor readings in this prototype are simulated."
    )


# ==================================================
# SIDEBAR
# ==================================================

st.sidebar.title("⚡ POWERGUARD AI")
st.sidebar.caption("AI ELECTRICAL SAFETY INTELLIGENCE")
st.sidebar.divider()

st.sidebar.markdown("### 👤 ACCOUNT")
st.sidebar.write(current_user["full_name"])
st.sidebar.caption(current_user["email"])
st.sidebar.caption(f"Role: {current_user['role'].title()}")

if st.sidebar.button("🚪 Logout", use_container_width=True):

    st.session_state.user = None

    if "last_alert_id" in st.session_state:
        del st.session_state["last_alert_id"]

    st.rerun()

st.sidebar.divider()

page = st.sidebar.radio(
    "NAVIGATION",
    [
        "Overview",
        "Electrical Monitoring",
        "Early Warning Center",
        "AI Investigation Reports",
        "Data Explorer",
        "Alert Center"
    ]
)

st.sidebar.divider()
st.sidebar.markdown("### SYSTEM STATUS")

if monitoring_status == "Monitoring service running":
    st.sidebar.success(monitoring_status)
else:
    st.sidebar.warning(monitoring_status)

st.sidebar.caption("Virtual sensor playback")
st.sidebar.caption("Dashboard refresh: 5 seconds")

# ==================================================
# HEADER
# ==================================================

st.title("⚡ POWERGUARD AI")

st.markdown(
    "### Intelligent Electrical Hazard Detection & Early Warning"
)

st.caption(
    "Automatic monitoring | Multi-agent investigation | "
    "Evidence-based risk intelligence"
)

st.divider()

# ==================================================
# PAGE 1: OVERVIEW
# ==================================================

if page == "Overview":

    st.subheader("🚀 Electrical Safety Overview")

    total = len(df)

    shock = int(
        df["shock_risk"].astype(bool).sum()
    )

    fire = int(
        df["fire_risk"].astype(bool).sum()
    )

    early = int(
        df["early_warning"].astype(bool).sum()
    )

    cards = [
        ("TOTAL READINGS", total, "card-blue"),
        ("SHOCK INDICATORS", shock, "card-purple"),
        ("FIRE INDICATORS", fire, "card-pink"),
        ("EARLY WARNINGS", early, "card-orange")
    ]

    columns = st.columns(4)

    for column, card in zip(columns, cards):

        with column:
            metric_card(*card)

    st.divider()

    left, right = st.columns(2)

    with left:

        st.markdown("### 📊 Hazard Distribution")

        counts = df["status"].value_counts().reset_index()
        counts.columns = ["Hazard", "Readings"]

        fig = px.pie(
            counts,
            names="Hazard",
            values="Readings",
            hole=0.48,
            template="plotly_dark"
        )

        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)"
        )

        st.plotly_chart(fig, use_container_width=True)

    with right:

        st.markdown("### ⚡ Electrical Readings")

        fig = px.scatter(
            df,
            x="current",
            y="temperature",
            color="status",
            hover_data=["voltage", "leakage_current"],
            template="plotly_dark"
        )

        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)"
        )

        st.plotly_chart(fig, use_container_width=True)

    st.divider()

    st.markdown("### 🤖 Automatic AI Monitoring")

    if monitoring_status == "Monitoring service running":

        st.success(
            "Automatic monitoring is active. "
            "AI agents investigate detected risk conditions."
        )

    else:

        st.warning(
            "Monitoring service is not currently running. "
            "Check the monitoring log."
        )

    st.divider()

    st.markdown("### 📄 Latest AI Root Cause Report")

    if latest_report:

        st.caption(
            f"Generated: "
            f"{latest_record.get('generated_at', 'Not available')}"
        )

        show_root_cause_report(latest_report)

    else:

        st.info(
            "Waiting for the first automatic AI investigation."
        )

# ==================================================
# PAGE 2: ELECTRICAL MONITORING
# ==================================================

elif page == "Electrical Monitoring":

    st.subheader("📡 Electrical Parameter Monitoring")

    st.info(
        "Current prototype uses simulated sensor readings."
    )

    parameter = st.selectbox(
        "Select electrical parameter",
        [
            "voltage",
            "current",
            "temperature",
            "leakage_current"
        ]
    )

    fig = px.line(
        df,
        x="timestamp",
        y=parameter,
        title=f"{parameter.replace('_', ' ').title()} Trend",
        markers=True,
        template="plotly_dark"
    )

    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)"
    )

    st.plotly_chart(fig, use_container_width=True)

    st.markdown("### Latest Available Reading")

    reading = df.iloc[-1]

    a, b, c, d = st.columns(4)

    a.metric("Voltage", f"{reading['voltage']} V")
    b.metric("Current", f"{reading['current']} A")
    c.metric("Temperature", f"{reading['temperature']} °C")
    d.metric("Leakage", f"{reading['leakage_current']} mA")

    st.write("Grounding:", reading["grounding_status"])
    st.write("Detection status:", reading["status"])

# ==================================================
# PAGE 3: EARLY WARNING CENTER
# ==================================================

elif page == "Early Warning Center":

    st.subheader("🚨 Developing Hazard Monitoring")

    early_df = df[
        df["early_warning"].astype(bool)
    ].copy()

    a, b, c = st.columns(3)

    a.metric("Trend Warnings", len(early_df))

    developing_fire = early_df["trend_evidence"].str.contains(
        "Temperature and current",
        case=False,
        na=False
    ).sum()

    developing_shock = early_df["trend_evidence"].str.contains(
        "Leakage current",
        case=False,
        na=False
    ).sum()

    b.metric("Fire Trend Signals", int(developing_fire))
    c.metric("Shock Trend Signals", int(developing_shock))

    st.divider()

    if early_df.empty:

        st.success(
            "No developing trend warnings in the dataset."
        )

    else:

        st.dataframe(
            early_df[
                [
                    "reading_id",
                    "timestamp",
                    "temperature",
                    "current",
                    "leakage_current",
                    "warning_type",
                    "trend_evidence"
                ]
            ],
            use_container_width=True,
            hide_index=True
        )

# ==================================================
# PAGE 4: AI INVESTIGATION REPORTS
# ==================================================

elif page == "AI Investigation Reports":

    st.subheader("🔍 AI Root Cause Reports")

    if not reports:

        st.warning(
            "No AI investigation reports have been saved yet."
        )

    else:

        st.metric("Completed Reports", len(reports))

        for index, record in enumerate(
            reversed(reports),
            start=1
        ):

            report = record.get("report", {})

            with st.expander(
                f"Report {index} | "
                f"{record.get('generated_at', 'Unknown time')}",
                expanded=(index == 1)
            ):

                show_root_cause_report(report)

# ==================================================
# PAGE 5: DATA EXPLORER
# ==================================================

elif page == "Data Explorer":

    st.subheader("🗂️ Electrical Dataset Explorer")

    selected_status = st.selectbox(
        "Filter by status",
        ["All"] + sorted(
            df["status"].astype(str).unique().tolist()
        )
    )

    filtered = (
        df if selected_status == "All"
        else df[df["status"].astype(str) == selected_status]
    )

    st.metric("Displayed Readings", len(filtered))

    st.dataframe(
        filtered,
        use_container_width=True,
        hide_index=True
    )

    st.download_button(
        "⬇️ Download CSV",
        data=filtered.to_csv(index=False).encode("utf-8"),
        file_name="powerguard_electrical_data.csv",
        mime="text/csv"
    )

# ==================================================
# PAGE 6: ALERT CENTER
# ==================================================

elif page == "Alert Center":

    st.subheader("🚨 PowerGuard AI Alert Center")

    st.info(
        "Software alerts generated from simulated sensor readings."
    )

    try:

        alerts = get_alert_history(limit=100)

        if not alerts:

            st.success("No alerts have been generated yet.")

        else:

            alert_df = pd.DataFrame(alerts)

            total_alerts = len(alert_df)

            critical = int(
                (alert_df["severity"] == "Critical").sum()
            )

            high = int(
                (alert_df["severity"] == "High").sum()
            )

            moderate = int(
                (alert_df["severity"] == "Moderate").sum()
            )

            a, b, c, d = st.columns(4)

            a.metric("Total Alerts", total_alerts)
            b.metric("Critical", critical)
            c.metric("High", high)
            d.metric("Moderate", moderate)

            st.divider()

            st.markdown("### Recent Alert History")

            for _, alert in alert_df.iterrows():

                severity = str(
                    alert.get("severity", "Unknown")
                )

                if severity == "Critical":

                    st.error(
                        f"🚨 {alert.get('alert_type')} | "
                        f"{severity} | ID: {alert.get('alert_id')}"
                    )

                elif severity in ("High", "Moderate"):

                    st.warning(
                        f"⚠️ {alert.get('alert_type')} | "
                        f"{severity} | ID: {alert.get('alert_id')}"
                    )

                else:

                    st.info(
                        f"ℹ️ {alert.get('alert_type')} | "
                        f"{severity} | ID: {alert.get('alert_id')}"
                    )

                st.write(alert.get("message", ""))

                st.caption(
                    f"Reading: {alert.get('reading_id')} | "
                    f"Created: {alert.get('created_at')}"
                )

                st.divider()

            st.download_button(
                "⬇️ Download Alert History",
                data=alert_df.to_csv(index=False).encode("utf-8"),
                file_name="powerguard_alert_history.csv",
                mime="text/csv"
            )

    except Exception as error:

        st.error(
            f"Unable to load alert history: {error}"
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
