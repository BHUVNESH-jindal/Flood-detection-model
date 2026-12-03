# 🌊 PREDICT FLOW Backend API (v2.0 Modular Architecture)

A hyper-local landslide & flash-flood early warning system backend powering real-time risk monitoring across hilly terrain wards (Uttarakhand).

---

## 🚀 Technology Stack & Features
- **FastAPI**: Modern, high-performance web framework with async WebSocket support.
- **Clean Modular Architecture**: Clean separation of concerns into `app/routers/`, `app/services/`, `app/models/`, `app/schemas/`, and `app/ml/`.
- **SQLite / SQLAlchemy ORM**: Lightweight local storage structured for simple migration to PostgreSQL (configured with WAL mode).
- **Pydantic v2**: Strict request & response validation and schemas.
- **XGBoost ML Risk Engine**: Calibrated Machine Learning hazard classifier (`MODEL_CARD.md`: Accuracy `0.7125`, Precision `0.7437`, Recall `0.7786`, $F_1 = 0.7607$, $ROC\text{-}AUC = 0.7929$).
- **JWT Role-Based Access Control (RBAC)**: Password hashing with SHA-256 / PBKDF2, token management, and role authorization (`district_official` vs `viewer`).
- **Multi-Language Alert Dissemination**: Contextual emergency advisory messages generated in **Hindi (`hi`)**, **English (`en`)**, and **Garhwali (`gar`)**.
- **SMS Alerting**: Threshold-based TextBee SMS alerts for opted-in registered users, independent of the existing WhatsApp subscriber flow.
- **GIS Safe Zone Evacuation Engine**: Haversine distance and cardinal direction calculation identifying nearest emergency safe zones.
- **PDF Incident Report Generator**: ReportLab integration generating official monsoonal risk audit documents.
- **Post-Disaster Community Relief Engine**: Incident activation, public disaster help submission, anti-spam honeypot + IP rate-limiting, phone number privacy masking (`+91 98765 *****`), and helper verification workflow.
- **Real-Time WebSockets (`WS /ws/telemetry`)**: Streams sensor updates submitted through the official telemetry simulation endpoint. Seeded readings are used until real sensor feeds are configured.

---

## 🛠️ Setup & Installation

### 1. Install Dependencies
```bash
cd backend
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```

To send risk reports, set `SMTP_EMAIL` to the Gmail account that sends mail and
`SMTP_APP_PASSWORD` to that account's Google App Password. Report recipients are
the authenticated user's email address; the sender credentials are server-side
configuration and are not the recipient's login credentials.

For a presentation without SMTP credentials, set `EMAIL_REPORT_DEMO_MODE=true`
in `backend/.env` or the repository-root `.env` (not only in `.env.example`).
The report endpoint will return a demo confirmation that clearly says no email
was sent. Keep this disabled when real delivery is expected.

### TextBee SMS Alerts

1. Install the TextBee app on an Android phone and grant it SMS permission.
2. Create a TextBee API key, then register the phone as a gateway device.
3. Copy the API key and device ID into `TEXTBEE_API_KEY` and
   `TEXTBEE_DEVICE_ID` in your local `backend/.env`.
4. Set `SMS_ENABLED=true` and `SMS_PROVIDER=textbee`. Keep secrets out of
   source control; `.env` is ignored by Git.

The gateway sends through the registered Android device. If SMS is disabled or
TextBee credentials are missing, the console provider logs the message instead
of claiming delivery. `SMS_MIN_RISK_LEVEL` defaults to `Warning`, and
`SMS_COOLDOWN_MINUTES` defaults to 60. Google sign-in registration collects a
mobile number (E.164; 10-digit Indian numbers are normalized to `+91`) and
district, with SMS alerts opted in by default.

### 3. Seed Database
Run the seed script to populate 18 realistic wards in Uttarakhand (Rudraprayag, Chamoli, Nainital), RBAC accounts, safe zones, historical incidents, initial sensor readings, and relief requests:
```bash
python seed_data.py
```
*(Or from root directory: `python -m backend.seed_data`)*

### 4. Start Server
Launch the FastAPI server with Uvicorn:
```bash
python -m uvicorn app.main:app --reload --port 8000
```
*(Or from root directory: `python -m uvicorn backend.main:app --reload --port 8000`)*

Interactive API documentation will be available at: **http://localhost:8000/docs**

---

## 🔐 Authentication & Control Room Demo Accounts (Development Only)

> **Demo-only notice:** These seeded accounts are created **only when `ENVIRONMENT=development`**. In any non-development environment, the backend refuses to start if `JWT_SECRET_KEY` is still `replace-with-a-long-random-value`.

The API enforces Role-Based Access Control (RBAC) via JWT Bearer Tokens:

| Username | Password | Role | Permissions |
| :--- | :--- | :--- | :--- |
| `admin_official` (demo-only) | `official123` | `district_official` | Full Read & Write (Can trigger emergency alerts, verify helpers, update request statuses & execute simulation spikes) |
| `observer` (demo-only) | `viewer123` | `viewer` | Read-Only (Can inspect map telemetry, view public relief feeds & download PDF reports) |

---

## 📱 WhatsApp and SMS Alerting

1. **Multi-Language Support**:
   - **Hindi (`hi`)**: "🚨 भूस्खलन एवं फ्लैश-फ्लड चेतावनी..."
   - **Garhwali (`gar`)**: "🚨 भूस्खलन र बाड़ै चेतावनी..."
   - **English (`en`)**: "🚨 LANDSLIDE & FLASH-FLOOD EMERGENCY WARNING..."

2. **Registered-user SMS alerts (TextBee / Console)**:
   - Default mode is **`console`** (`SMS_ENABLED=false` or missing `TEXTBEE_API_KEY` / `TEXTBEE_DEVICE_ID`), which logs SMS payloads without delivering them.
   - SMS alerts are queued as a FastAPI background task **when an official triggers an alert (`POST /alerts/trigger`), invokes `POST /admin/alerts/simulate`, or simulates a high-risk reading (`POST /wards/{id}/simulate-reading`)** — not automatically by a background risk job (`apscheduler` in `requirements.txt` is unused for alert dispatch).
   - Configuration variables: `SMS_ENABLED`, `TEXTBEE_API_KEY`, `TEXTBEE_DEVICE_ID`, `SMS_MIN_RISK_LEVEL` (default `Warning`), `SMS_COOLDOWN_MINUTES` (default `60`, applied only to `sent` rows), and `SMS_BATCH_SIZE` (default `50`).
   - Officer-initiated `wa.me` WhatsApp deep links remain separate and do not act as an SMS fallback.

---

## 📡 API Endpoints Summary

| Method | Endpoint | Authorization | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/login` | Public | Authenticate user & acquire JWT Bearer Token |
| `GET` | `/auth/me` | Bearer Token | Fetch authenticated user profile |
| `GET` | `/wards` | Public | List all wards with ML risk level & nearest safe zone |
| `GET` | `/wards/{id}` | Public | Detailed ward telemetry, sensors, risk factors & nearest safe zone |
| `GET` | `/wards/{id}/readings?hours=72` | Public | Time-series sensor readings for charts |
| `GET` | `/wards/{id}/incidents` | Public | Historical incident log for ward |
| `GET` | `/wards/{id}/report` | Public | Generate & download official PDF Incident Report |
| `POST` | `/wards/{id}/simulate-reading` | `district_official` | Inject custom sensor reading, recalculate ML risk & broadcast |
| `POST` | `/wards/{id}/activate-incident` | `district_official` | Activate disaster mode for ward |
| `POST` | `/wards/{id}/deactivate-incident` | `district_official` | Deactivate incident mode for ward |
| `GET` | `/wards/{id}/relief-status` | Public / Optional Token | Get active banner info, requests & helpers (masked phone numbers for public) |
| `POST` | `/relief-requests` | Public | Public submission of urgent relief request (anti-spam + IP rate limit) |
| `PATCH` | `/relief-requests/{id}` | Official / Helper | Update request fulfillment status (`open`, `in_progress`, `fulfilled`) |
| `POST` | `/relief-providers` | Public | Public volunteer/helper registration |
| `PATCH` | `/relief-providers/{id}/verify` | `district_official` | Verify registered helper with SDMA verification badge |
| `GET` | `/donation-links` | Public | Curated third-party SDRF/PMNRF government fund links |
| `GET` | `/safe-zones` | Public | List all registered emergency evacuation safe zones |
| `GET` | `/alerts` | Public | Query alert history log with multi-channel details |
| `POST` | `/alerts/trigger` | `district_official` | Manually dispatch WhatsApp and queue qualifying district SMS alerts |
| `POST` | `/admin/sms/test` | `district_official` | Send a test SMS to a number |
| `POST` | `/admin/alerts/simulate` | `district_official` | Queue a simulated SMS alert for a district |
| `POST` | `/alerts/email-report` | Bearer Token | Email the risk report to the authenticated user's email address |
| `WS` | `/ws/telemetry` | Public | Receive telemetry updates when a new sensor reading is submitted |
| `GET` | `/health` | Public | System health & operational status |
| `GET` | `/system-health` | Public | Comprehensive data mesh diagnostics |
| `GET` | `/risk-thresholds` | Public | Risk level threshold configurations |

---

## 🧪 Testing & Verification

Run the automated backend test suite:
```bash
python test_api.py
```
*(Or from root directory: `python -m backend.test_api`)*
