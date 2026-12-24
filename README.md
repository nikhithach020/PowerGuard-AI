# ⚡ PowerGuard AI
### Agentic AI-Powered Electrical Hazard Detection, Investigation & Early Warning Platform

**PowerGuard AI** is an intelligent electrical safety monitoring platform designed to identify developing electrical hazards, investigate possible root causes using collaborative AI agents, and generate early-warning alerts before a potential incident occurs.

> **Our vision:** Detect electrical risks early. Understand why they happen. Help prevent dangerous incidents.

---

## 🚨 Problem Statement

Electrical hazards such as overheating, current overload, electrical leakage, and grounding faults can develop gradually.

Traditional monitoring systems often rely on fixed thresholds and basic alarms. They may identify abnormal readings but cannot independently investigate possible causes or explain developing risks.

PowerGuard AI aims to bridge this gap through automated monitoring and agentic AI-based investigation.

## 💡 Our Solution

PowerGuard AI combines sensor-data monitoring, risk detection, and multiple AI agents to provide intelligent electrical hazard analysis.

The platform:

- Automatically monitors incoming electrical readings.
- Detects abnormal electrical conditions and developing risk patterns.
- Uses collaborative AI agents to investigate potential hazards.
- Evaluates possible root causes using available evidence.
- Generates intelligent early-warning reports.
- Displays live monitoring information through a dashboard.

## 🧠 Agentic AI Architecture

PowerGuard AI uses multiple AI agents coordinated by an orchestrator.

### 1. Investigation Agent
Examines electrical readings, identifies abnormal patterns, and investigates supporting evidence.

### 2. Diagnosis Agent
Analyzes investigation findings and reasons about possible electrical fault causes.

### 3. Confidence Agent
Reviews the available evidence, evaluates the diagnosis, and determines whether further review or human inspection is required.

### 4. Agent Orchestrator
Coordinates the agents, delegates bounded follow-up reviews, manages their workflow, and generates the final assessment.

**The agents use Google's Gemini API for AI reasoning.** Deterministic Python-based checks support sensor processing and safety-related detection.

## 🔄 System Workflow

```text
Virtual Sensor Simulator
          |
          v
Electrical Sensor Readings
          |
          v
Automatic Monitoring Service
          |
          v
Hazard Detection & Trend Analysis
          |
          v
      AI Orchestrator
          |
     +----+----+
     |    |    |
     v    v    v
Investigation
     |
     v
Diagnosis Agent
     |
     v
Confidence Agent
     |
     v
Final AI Assessment
     |
     v
Early Warning & Root Cause Report
     |
     v
PowerGuard AI Dashboard
```

## ✨ Key Features

- Automated electrical monitoring.
- Virtual sensor simulation for software demonstration.
- Fire-risk and shock-risk detection.
- Electrical parameter and trend analysis.
- Multi-agent AI investigation.
- Possible root-cause analysis.
- Confidence-based AI assessment.
- Early-warning alerts.
- Monitoring dashboard and visual analytics.
- User registration and login.
- Property management.

## 🛠️ Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Dashboard | Streamlit |
| AI Reasoning | Google Gemini API |
| Data Processing | Pandas, NumPy |
| Visualization | Plotly |
| Database | SQLite |
| Environment Management | Python Virtual Environment |
| Version Control | Git & GitHub |

## 📂 Project Structure

```text
PowerGuard-AI/
│
├── agents/
│   ├── investigation_agent.py
│   ├── diagnosis_agent.py
│   ├── confidence_agent.py
│   └── orchestrator.py
│
├── dashboard/
│   ├── app.py
│   └── property_service.py
│
├── database/
│   ├── db.py
│   ├── auth.py
│   └── alert_service.py
│
├── detection/
│   └── hazard_detection.py
│
├── monitoring/
│   ├── monitor_service.py
│   └── virtual_sensor.py
│
├── data/
│   └── electrical_readings.csv
│
├── tests/
│
├── main.py
├── generate_data.py
├── requirements.txt
├── .gitignore
└── README.md
```

## ⚙️ Installation & Setup

### Prerequisites

- Python 3.12 or later.
- Git.
- Google Gemini API key.

### 1. Clone the Repository

```bash
git clone https://github.com/nikhithach020/PowerGuard-AI.git
cd PowerGuard-AI
```

### 2. Create a Virtual Environment

```bash
python -m venv venv
```

Activate it on Windows:

```powershell
.\venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure the Gemini API Key

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_gemini_api_key
```

Replace the placeholder with your own API key.

**Never upload your `.env` file or API key to GitHub.**

### 5. Run the Monitoring System

```bash
python main.py
```

### 6. Launch the Dashboard

Open a second terminal, activate the virtual environment, and run:

```bash
streamlit run dashboard/app.py
```

Open the local URL displayed in the terminal, usually:

```text
http://localhost:8501
```

## 🔮 Future Enhancements

- Integration with real electrical sensors.
- ESP32 and IoT-based data acquisition.
- Cloud-based continuous monitoring.
- Mobile application integration.
- Authorized SMS and emergency notifications.
- Advanced predictive analytics.
- Multi-property and industrial deployment.

## ⚠️ Prototype Disclaimer

PowerGuard AI is currently a software prototype using simulated electrical sensor readings. Its thresholds and risk assessments are illustrative and have not been validated for real-world electrical protection.

AI-generated root causes are possible explanations, not confirmed diagnoses. The platform is not safety-certified and does not replace electrical protection devices, qualified electricians, or professional inspections.

No real electrical equipment is controlled by this prototype.

## 👩‍💻 Project Information

**Project:** PowerGuard AI  
**Domain:** Artificial Intelligence | Electrical Safety | Agentic AI  
**Repository:** https://github.com/nikhithach020/PowerGuard-AI

---

*Building smarter electrical safety through collaborative AI intelligence.* ⚡