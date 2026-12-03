# ⛰️ PREDICT FLOW: Landslide & Flash-Flood Early Warning & Post-Disaster Relief System (v2.0)

**PREDICT FLOW** is an integrated, hyper-local disaster management platform designed for hilly terrain wards (focused on Uttarakhand river valleys like Rudraprayag, Chamoli, and Nainital). It combines **pre-disaster hazard prediction & real-time monitoring** with a dedicated **post-disaster relief & community support coordination portal**.

---

## 🌟 System Architecture & Scope

```
                             ┌──────────────────────────────────────────────┐
                             │       SDMA / DDMA Control Room               │
                             └──────────────────────┬───────────────────────┘
                                                    │
                 ┌──────────────────────────────────┴──────────────────────────────────┐
                 ▼                                                                     ▼
  ┌───────────────────────────────┐                                     ┌───────────────────────────────┐
  │      PRE-DISASTER PHASE       │                                     │     POST-DISASTER RELIEF      │
  │     Prediction & Alerting     │                                     │     Community Support Page    │
  ├───────────────────────────────┤                                     ├───────────────────────────────┤
  │ • GPM IMERG / GSMaP / GFS     │                                     │ • Activates on Critical Alert │
  │   (with simulated fallback)   │                                     │ • Live Request Feed & Filters │
  │ • ML & Physics Risk Engine    │ ────────────── Escalation ─────────►│ • Public "Report Need" Form   │
  │ • Interactive Risk Map        │          (or Official Declared)     │ • Public "Register Helper"    │
  │ • Safe Zone GIS Routing       │                                     │ • Phone Privacy & Anti-Spam   │
  │ • WhatsApp + TextBee SMS      │                                     │ • External Donation Links     │
  │ • PDF Audit Report Export     │                                     │                               │
  └───────────────────────────────┘                                     └───────────────────────────────┘
```

The system operates across two clear phases:

1. **Pre-Disaster Phase (Prediction & Alerting Dashboard)**:
   - Software-only rainfall ingestion from **GPM IMERG (NASA/JAXA)**, **GSMaP (JAXA)**, and **GFS (NOAA NOMADS)** (with deterministic simulated fallback when credentials/APIs are unavailable), paired with ward soil saturation and slope baselines.
   - Computes risk levels (`Safe`, `Watch`, `Warning`, `Critical`) using geotechnical Factor-of-Safety thresholds & calibrated XGBoost ML classifier (`backend/MODEL_CARD.md`: Accuracy `0.7125`, Precision `0.7437`, Recall `0.7786`, $F_1 = 0.7607$, $ROC\text{-}AUC = 0.7929$).
   - Queues SMS alerts through TextBee (or logs to `console` by default) for opted-in registered users when an official triggers an alert or simulation for a district at or above `SMS_MIN_RISK_LEVEL`; officer-initiated `wa.me` WhatsApp deep links remain available.
   - Calculates nearest evacuation safe zones via Haversine GIS distance logic.
   - Offers single-click PDF Monsoonal Risk Audit Report exports per ward.

2. **Post-Disaster Phase (Relief & Recovery Portal)**:
   - **Activates per-ward** when a `Critical` risk escalation occurs or when a District Official manually declares an active incident.
   - **4 Core Portal Views**:
     1. 🚨 **Live Alerts & Safety**: Real-time risk status, simulation controls, interactive GIS map, and telemetry details.
     2. 🛡️ **Verified Shelters**: Dedicated safe zone registry, evacuation routes, capacity stats, and available supplies.
     3. 🆘 **Community Relief & Charity**: Public disaster help request submission, live relief request feed, helper registration, official verification badges, and third-party SDRF/PMNRF donation links.
     4. 📞 **Emergency Numbers**: One-touch access to disaster helplines (Dial 1077, NDRF, SDRF, Police, Medical, DEOC).
   - **Public Access without Login**: Citizens and volunteers during active events can submit relief requests and register helper services without friction.
   - **Privacy & Safety Controls**: Requester phone numbers are masked publicly (`+91 98765 *****`) to prevent harassment, unmasked only for authenticated officials and verified helpers. Includes anti-spam honeypot inputs and IP rate limiting.
   - **Official Verification**: Officials verify volunteer/NGO helpers (`SDMA VERIFIED`) and update request fulfillment statuses.
   - **Curated Third-Party Fund Links**: Direct links to registered government funds (Uttarakhand SDRF & PMNRF) with an explicit notice that this platform does not collect or hold money directly.

---

## 🛠️ Technology Stack

### Backend
- **Framework**: FastAPI (Python 3.10+) with async WebSockets (`/ws/telemetry`).
- **Architecture**: Clean modular architecture (`app/routers/`, `app/services/`, `app/models/`, `app/schemas/`, `app/ml/`).
- **Database & ORM**: SQLite / SQLAlchemy ORM (configured with WAL mode for concurrency, PostgreSQL ready).
- **Machine Learning**: XGBoost classifier trained on historical monsoonal landslide/flood features.
- **Authentication**: Role-Based Access Control (RBAC) with JWT Bearer Tokens and Passlib (`pbkdf2_sha256`) password hashing.
- **Alert Dissemination**: Existing WhatsApp deep links and batched TextBee SMS alerts for opted-in users.
- **Reporting**: ReportLab PDF document generator.

### Frontend
- **Framework**: React 18 + Vite.
- **Styling**: Vanilla CSS + custom design system (Dark Slate UI palette `#0b1120`).
- **Icons**: Lucide React icon suite.
- **Real-Time Data**: WebSocket streaming client (`api.js`).

---

## 📁 Repository Directory Structure

```
Flood-detection-model/
├── run.py                          # Unified startup script
├── start.bat                       # Windows launcher for backend + frontend
├── backend/
│   ├── app/
│   │   ├── ml/                     # Saved XGBoost model artifact (landslide_xgb_model.joblib)
│   │   ├── models/                 # SQLAlchemy ORM database models (db_models.py)
│   │   ├── routers/                # FastAPI routers (admin, alerts, auth, relief, shelters, telemetry, wards)
│   │   ├── schemas/                # Pydantic v2 request & response schemas (api_schemas.py)
│   │   ├── services/               # Auth, ML/risk engine, rainfall feeds, location risk, PDF, safe zones,
│   │   │                           # email report, WhatsApp links, SMS provider, SMS alert service, phone utils
│   │   ├── config.py               # Application settings & environment configuration
│   │   ├── database.py             # SQLAlchemy engine & session setup
│   │   ├── main.py                 # FastAPI core application instance & WebSocket endpoints
│   │   └── __init__.py
│   ├── .env.example                # Environment variables template
│   ├── main.py                     # Backend entry point forwarder
│   ├── MODEL_CARD.md               # Machine Learning model card & evaluation metrics
│   ├── README.md                   # Backend documentation
│   ├── requirements.txt            # Python backend dependencies
│   ├── seed_data.py                # Database seeder (18 wards, safe zones, demo accounts, sample ledger)
│   ├── train_model.py              # XGBoost + Platt scaling model training script
│   ├── test_api.py                 # API, RBAC, and relief endpoint test suite
│   ├── test_email_report.py        # Gmail risk report unit tests
│   ├── test_security.py            # Google OAuth & production security tests
│   └── test_sms_alerts.py          # TextBee SMS, cooldown, district matching & opt-out tests
│
└── frontend/
    ├── android/                    # Capacitor Android native project
    ├── capacitor.config.json       # Capacitor mobile build config
    ├── index.html                  # HTML entry point
    ├── package.json                # Node.js dependencies
    ├── vite.config.js              # Vite build configuration
    └── src/
        ├── api.js                  # Centralized API client & WebSocket listener
        ├── App.jsx                 # Main portal router, auth state & citizen/admin shell
        ├── index.css               # Global design system & theme variables
        ├── data/                   # Severity config & Uttarakhand GeoJSON boundaries
        ├── services/               # Mobile network/offline helper (mobileNativeService.js)
        └── components/
            ├── Header.jsx                      # Citizen navigation bar & SMS account preferences popover
            ├── LiveAlertsSafetyView.jsx        # Risk checker, GIS map, advisories & email report controls
            ├── LocationRiskCheck.jsx           # Address / coordinate hazard evaluation widget
            ├── VerifiedSheltersView.jsx        # Dedicated safe shelters tab with capacity stats & map view
            ├── ReliefCharityView.jsx           # Post-disaster relief portal with request feed & donation links
            ├── EmergencyNumbersView.jsx        # Emergency helplines tab (Dial 1077, NDRF, SDRF, DEOC)
            ├── RequestDisasterHelpModal.jsx    # Relief request submission modal
            ├── MapView.jsx                     # Interactive Leaflet / GIS risk map with safe zone markers
            ├── TriggerAlertModal.jsx           # Official-only WhatsApp + SMS alert dispatch modal
            ├── KeyboardShortcutsModal.jsx      # Control room shortcut keys modal
            ├── DisseminationLog.jsx            # Emergency alert dispatch log component
            ├── admin/                          # Official-only SDMA console (login, dashboard, alerts,
            │                                   # relief requests, providers, demo donations ledger)
            ├── auth/                           # Citizen & official LoginPage.jsx
            ├── landing/                        # Public LandingPage.jsx
            └── mobile/                         # MobileBottomNav.jsx & MobileOfflineBanner.jsx
```

---

## 🔐 Default Demo & Control Room Accounts (Development Only)

> **Demo-only notice:** The seeded accounts below are created **only when `ENVIRONMENT=development`** and must not be used in production. Outside development, startup is refused if `JWT_SECRET_KEY` is left as the placeholder `replace-with-a-long-random-value`.

The system implements Role-Based Access Control (RBAC):

| Username | Password | Role | Permissions |
| :--- | :--- | :--- | :--- |
| `admin_official` (demo-only) | `official123` | `district_official` | Full Access: Activate/deactivate incidents, verify helpers, update request statuses, broadcast emergency alerts, run simulation spikes |
| `officer.rawat@uk-relief.gov.in` (demo-only) | `official123` | `district_official` | Demo district official login for Chamoli |
| `observer` (demo-only) | `viewer123` | `viewer` | Read-Only: Inspect risk map telemetry, view public relief feeds, download PDF reports |

---

## ⚡ Quick Start Guide

### 1. Prerequisites
- Python 3.10+
- Node.js 18+ and npm

### 2. Backend Setup
```bash
# Navigate to backend directory
cd backend

# Install backend dependencies
pip install -r requirements.txt

# Seed database with initial wards, active incidents, relief requests, and safe zones
python seed_data.py

# Start FastAPI server
python -m uvicorn app.main:app --reload --port 8000
```
*Alternatively, from the project root directory:*
```bash
python -m backend.seed_data
python -m uvicorn backend.main:app --reload --port 8000
```

Backend API interactive documentation will be live at: **http://localhost:8000/docs**

### 3. Frontend Setup
Open a new terminal window:
```bash
cd frontend

# Install dependencies
npm install

# Start Vite development server
npm run dev
```
Frontend application will be live at: **http://127.0.0.1:5173**

### 📱 SMS Alerting Setup (TextBee Android Gateway)

By default, SMS alerting runs in **`console` mode** (`SMS_ENABLED=false`), where SMS messages are logged locally and never sent over a cellular carrier. SMS alerts are dispatched as a FastAPI background task **only when an official triggers an alert (`POST /alerts/trigger`), runs an admin simulation (`POST /admin/alerts/simulate`), or simulates a high-risk reading (`POST /wards/{id}/simulate-reading`)** — not automatically by a background risk polling job (`apscheduler` is listed in `requirements.txt` but is not used for automatic alert dispatch).

To enable live SMS dispatch via the TextBee Android gateway, set the following in `.env` (or `backend/.env`):

```env
SMS_ENABLED=true
SMS_PROVIDER=textbee
TEXTBEE_API_KEY=your_textbee_api_key
TEXTBEE_DEVICE_ID=your_textbee_device_id
SMS_MIN_RISK_LEVEL=Warning
SMS_COOLDOWN_MINUTES=60
SMS_BATCH_SIZE=50
```

- **`SMS_ENABLED`**: Set `true` to enable TextBee HTTP delivery (`false` keeps `console` simulation mode).
- **`TEXTBEE_API_KEY` / `TEXTBEE_DEVICE_ID`**: Credentials from your TextBee dashboard. If either is missing, the backend automatically falls back to `console` mode.
- **`SMS_MIN_RISK_LEVEL`**: Minimum risk level (`Safe`, `Watch`, `Warning`, `Critical`) required to queue SMS alerts.
- **`SMS_COOLDOWN_MINUTES`**: Minimum minutes after a **successfully `sent`** SMS before another alert is sent to the same user and district (`failed` and `console` rows do not block retries).
- **`SMS_BATCH_SIZE`**: Maximum recipient phone numbers per TextBee batch request.

### Windows: Start Both Services
After installing the backend and frontend dependencies, run `start.bat` from the repository root. It initializes the database without resetting existing data, starts the API, waits for `/health`, and then starts Vite at **http://127.0.0.1:5173**. In development only, it generates a temporary JWT signing key when `JWT_SECRET_KEY` is not set; the key is not written to disk. Manual backend startup requires `JWT_SECRET_KEY` to be configured in the environment or a local `.env` file.

---

## 📡 API Endpoints Reference

### 🔐 Authentication
- `POST /auth/login`: Authenticate official/user and receive JWT token.
- `GET /auth/me`: Retrieve current user profile.

### ⛰️ Wards & Telemetry (Pre-Disaster)
- `GET /wards`: List all wards with current risk scores, levels, and nearest safe zone.
- `GET /wards/{id}`: Detailed telemetry for a specific ward.
- `GET /wards/{id}/readings`: Time-series sensor readings (rainfall 1h/24h/72h, soil moisture, slope angle).
- `GET /wards/{id}/incidents`: Historical disaster incident log.
- `GET /wards/{id}/report`: Export and download PDF monsoonal hazard audit report.
- `POST /wards/{id}/simulate-reading`: Inject custom sensor reading (Official only).

### 🚨 Emergency Alerts & Safe Zones
- `GET /safe-zones`: List evacuation safe zones with capacities and coordinates.
- `GET /alerts`: Log of dispatched multi-lingual alerts.
- `POST /alerts/trigger`: Manually dispatch emergency alert (Official only).
- `WS /ws/telemetry`: Real-time updates when an official submits a new sensor reading. Seeded readings are used until real sensor feeds are configured.

### 🆘 Post-Disaster Relief & Recovery
- `POST /wards/{id}/activate-incident`: Activate active disaster mode for a ward (Official only).
- `POST /wards/{id}/deactivate-incident`: Mark recovery complete and deactivate incident (Official only).
- `GET /wards/{id}/relief-status`: Get active incident banner info, relief requests, and relief helpers (requester phone numbers are masked for public users).
- `POST /relief-requests`: Public submission of urgent community needs (No login required; anti-spam honeypot + IP rate limiting).
- `PATCH /relief-requests/{id}`: Update request status (`open`, `in_progress`, `fulfilled`) or hide entry (Official / verified helper).
- `POST /relief-providers`: Public helper/volunteer registration (starts unverified).
- `PATCH /relief-providers/{id}/verify`: Verify a registered helper (Official only).
- `GET /donation-links`: Curated external donation link directory for third-party funds.

### 🏥 System & Diagnostics
- `GET /health`: Basic operational status.
- `GET /system-health`: Detailed data mesh & system health metrics.
- `GET /risk-thresholds`: Risk level threshold score configurations.

---

## 🧪 Testing & Verification

Run the automated backend test suite to test authentication, RBAC, simulation spikes, PDF generation, and all relief endpoints:

```bash
python -m backend.test_api
```

To test frontend production compilation:
```bash
cd frontend
npm run build
```

---

## 🛡️ Non-Financial Handling Compliance Notice

> **Important**: This platform does **NOT** process, collect, or hold monetary payments directly. All donation links provided in the Post-Disaster Relief section direct to verified third-party government funds (**Uttarakhand SDRF**, **PMNRF**) or accredited charities, accompanied by prominent disclaimer notices across the UI and API documentation.
