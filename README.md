# CareRoute — Patient Triage Chatbot

A production-oriented healthcare triage chatbot that collects patient intake details, runs a deterministic local emergency safety check, routes symptoms via OpenAI (online) or a deterministic rule-based router (offline/fallback), retrieves a doctor from **strictly one permitted data source**, supports explicit-confirmation appointment booking with database-level double-booking protection, and maintains a sanitized audit log.

> **Medical Disclaimer:** This is not a medical diagnosis. This software is not clinically validated or certified as a medical device. In an emergency, call **112** or ambulance **108** immediately.

---

## 1. Project Overview

CareRoute routes every patient triage request into exactly one category:
- `EMERGENCY` — Immediate life-saving instructions (zero doctor source lookups).
- `GENERAL` — General Physician lookup exclusively from `backend/data/gp_doctors.xlsx`.
- `SPECIALIST` — Specialist lookup exclusively from the SQLite/PostgreSQL `specialists` table.

---

## 2. Features

- **Safety-First Triage:** Deterministic `EmergencySafetyChecker` runs before AI routing and cannot be downgraded by OpenAI.
- **Online AI + Offline Fallback:** Uses the official OpenAI SDK (`OPENAI_MODEL` configurable) online, and seamlessly falls back to `RuleBasedRouter` on timeouts, malformed JSON, invalid routes/specialties, missing API keys, or offline mode.
- **Strict One-Source-Only Dispatcher:** Enforces complete isolation between `ExcelGpSource` and `DbSpecialistSource`. Missing doctors return `REFER` instead of querying the other source.
- **Transactional Appointment Booking:** Runs only after explicit confirmation, books the first available slot, and prevents double booking via a database `UNIQUE(doctor_id, slot)` constraint.
- **Privacy-Preserving Audit Logs:** Separate `triage_log` table and read-only `GET /api/logs` endpoint without storing full symptom text or API keys.
- **Modern Responsive PWA:** React 18 + Vite + Light/Dark theme + Connectivity indicator + Service Worker offline shell.

---

## 3. Technology Stack

- **Backend:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.x, SQLite (local/offline) / PostgreSQL (online production), `openpyxl`, `openai`, `uvicorn`, `python-dotenv`, `pytest`, `httpx`.
- **Frontend:** React 18, Vite, JavaScript, HTML5, CSS3, Fetch API, `vite-plugin-pwa`, Vitest, React Testing Library.
- **DevOps / Hosting (₹0 infrastructure):** Docker, Docker Compose, GitHub, Cloudflare Pages (frontend), Render Free Web Service (backend), Neon Free PostgreSQL (persistent online DB).

---

## 4. Architecture

```mermaid
flowchart TD
    UI[React 18 PWA Frontend] -->|POST /api/chat| API[FastAPI + Pydantic v2]
    UI -->|GET /api/logs| LOGS[Read-Only Logs Endpoint]
    API --> ESC[EmergencySafetyChecker]
    ESC -->|Red-Flag Detected| DISP[Strict One-Source Dispatcher]
    ESC -->|No Emergency| MODE{Online & LLM Enabled?}
    MODE -->|Yes| OAI[OpenAIRouter]
    OAI -->|Valid RouterDecision| DISP
    OAI -->|Timeout / Invalid JSON / Error| RBR[RuleBasedRouter]
    MODE -->|No / Offline| RBR
    RBR --> DISP

    DISP -->|EMERGENCY| NONE[source_used = NONE]
    DISP -->|GENERAL| EXCEL[ExcelGpSource: gp_doctors.xlsx]
    DISP -->|SPECIALIST| DB[DbSpecialistSource: specialists table]

    EXCEL -->|Doctor Found & Confirmed| APPT[AppointmentService: UNIQUE doctor_id+slot]
    DB -->|Doctor Found & Confirmed| APPT
    EXCEL -->|None Found| REFER[Return REFER]
    DB -->|None Found| REFER

    DISP --> AUDIT[(triage_log table)]
    APPT --> AUDIT
```

---

## 5. Folder Structure

```text
Hospital Chatbot/
├── backend/
│   ├── app/
│   │   ├── api/routes.py
│   │   ├── database/session.py
│   │   ├── models/{specialist,appointment,triage_log}.py
│   │   ├── schemas/triage.py
│   │   ├── services/
│   │   │   ├── router_service.py
│   │   │   ├── emergency_checker.py
│   │   │   ├── openai_router.py
│   │   │   ├── rule_based_router.py
│   │   │   ├── dispatcher.py
│   │   │   ├── appointment_service.py
│   │   │   └── logging_service.py
│   │   ├── sources/{excel_gp_source,db_specialist_source}.py
│   │   ├── config.py
│   │   └── main.py
│   ├── data/gp_doctors.xlsx
│   ├── scripts/seed_specialists.py
│   ├── tests/
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── public/{icon-192,icon-512}.svg
│   ├── src/
│   │   ├── components/{PatientForm,ChatWindow,ResultCard,EmergencyBanner,ConfirmAppointmentButton}.jsx
│   │   ├── hooks/{useTheme,useConnectivity}.js
│   │   ├── pages/LogsPage.jsx
│   │   ├── services/api.js
│   │   ├── styles/theme.css
│   │   ├── __tests__/App.test.jsx
│   │   ├── App.jsx
│   │   └── main.jsx
│   ├── Dockerfile
│   ├── package.json
│   └── vite.config.js
├── .env.example
├── .gitignore
├── docker-compose.yml
├── render.yaml
└── README.md
```

---

## 6. Backend Installation

```bash
cd backend
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate
pip install -r requirements.txt
```

---

## 7. Frontend Installation

```bash
cd frontend
npm install
```

---

## 8. Environment Variables

Copy `.env.example` to `.env` (or `backend/.env` and `frontend/.env`):

- `APP_ENV`: `development` or `production`
- `DATABASE_URL`: `sqlite:///./data/triage.db` (local/offline) or PostgreSQL URL (online production)
- `GP_EXCEL_PATH`: `./data/gp_doctors.xlsx`
- `CORS_ORIGINS`: comma-separated allowed frontend origins
- `AI_PROVIDER`: `openai` (default) or `gemini`
- `OPENAI_API_KEY`: your existing OpenAI API key (backend-only, never exposed to frontend)
- `OPENAI_MODEL`: e.g., `gpt-4o-mini`
- `GEMINI_API_KEY`: optional Google Gemini API key (backend-only, free tier available)
- `GEMINI_MODEL`: e.g., `gemini-2.5-flash`
- `LLM_ENABLED`: `true` (online) or `false` (offline)
- `OPENAI_TIMEOUT_SECONDS`: `15`
- `VITE_API_URL`: backend base URL for the frontend (e.g., `http://localhost:8000`)

---

## 9. OpenAI API Configuration

Set `OPENAI_API_KEY`, `OPENAI_MODEL`, and `LLM_ENABLED=true` in `backend/.env`. OpenAI is used strictly for structured triage classification (`priority`, `route`, `specialty`, `reason`) validated via Pydantic `RouterDecision`. It has no access to Excel, SQLite/PostgreSQL, or appointments.

---

## 10. Online Execution

Start the backend with OpenAI enabled:
```bash
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Start the frontend:
```bash
cd frontend
npm run dev
```

---

## 11. Offline Execution

After installing dependencies once, disconnect from the internet and run locally with `LLM_ENABLED=false` (or an empty `OPENAI_API_KEY`):
```bash
cd backend
# PowerShell: $env:LLM_ENABLED="false"; $env:OPENAI_API_KEY=""
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
In a second terminal, serve the built PWA or dev server locally:
```bash
cd frontend
npm run preview
```
Core triage, emergency detection, Excel GP lookup, SQLite specialist lookup, appointment booking, and audit logging operate with zero external API calls.

---

## 12. PWA Installation

1. Build the frontend: `cd frontend && npm run build`
2. Open the app in Chrome/Edge over HTTPS or `localhost`.
3. Click the browser's **Install CareRoute** icon in the address bar to install the standalone PWA with cached static assets (`dist/sw.js` and `dist/manifest.webmanifest`).

---

## 13. Docker Setup

Run both services locally with persistent volume `./backend/data:/app/data`:
```bash
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000/health`

---

## 14. Free Online Deployment

### Verified Free-Tier Stack (₹0 Infrastructure)

| Component | Provider | Verified Free Tier Limits | Credit Card | Persistence / Notes |
|---|---|---|---|---|
| **Frontend** | Cloudflare Pages | Unlimited static bandwidth, 500 builds/month, HTTPS | Not required | Ideal for Vite React PWA |
| **Backend** | Render Free Web Service | 750 instance hrs/month, 512 MB RAM, HTTPS | Not required | Sleeps after 15 min idle (30–60s cold start); **ephemeral disk** |
| **Database** | Neon Free PostgreSQL | 1 GB storage/project, 100 CU-hrs/month | Not required | **Persistent**; solves Render's ephemeral disk |

> **Important:** Because Render's free web service uses an ephemeral filesystem, **do not store production SQLite data on Render's local disk**. Point `DATABASE_URL` to Neon Free PostgreSQL in production.

### Deployment Steps
1. **Database (Neon):** Create a free project on Neon, copy the PostgreSQL connection string (`postgresql+psycopg://...`).
2. **Backend (Render):** Connect your GitHub repo using `render.yaml` (Docker runtime, `rootDir: backend`), set `DATABASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `LLM_ENABLED=true`, and `CORS_ORIGINS=https://<your-pages-domain>.pages.dev`.
3. **Frontend (Cloudflare Pages):** Connect your GitHub repo, set root directory `frontend`, build command `npm run build`, output directory `dist`, and environment variable `VITE_API_URL=https://<your-render-service>.onrender.com`.
4. **Verify Public URLs:** Check `GET https://<your-render-service>.onrender.com/health` returns `{"status":"ok",...}` and test a triage request from the Cloudflare Pages URL.

---

## 15. API Endpoints

- `GET /health` — Returns service health, `app_env`, and `llm_enabled`.
- `POST /api/chat` — Validates `ChatRequest`, routes triage, dispatches to at most one doctor source, optionally books an appointment, logs to `triage_log`, and returns `ChatResponse`.
- `GET /api/logs?patient_id=` — Read-only audit log query with optional `patient_id` filter.

---

## 16. Database Initialization

Tables (`specialists`, `appointments`, `triage_log`) are automatically created on FastAPI startup via `init_db()`.

---

## 17. Excel Doctor Data Format

Located at `backend/data/gp_doctors.xlsx` (auto-generated with 5 sample GPs if missing). Required columns:
`doctor_id | name | qualification | available_days | slot_times | description | active`

---

## 18. Specialist Seed Instructions

Seeding runs automatically on startup if `specialists` is empty, or manually via:
```bash
cd backend
python scripts/seed_specialists.py
```
Populates 8 specialists across `cardiology`, `dermatology`, `orthopedics`, `neurology`, `ENT`, `gastroenterology`, and `pediatrics`.

---

## 19. Testing Instructions

**Backend (69 tests):**
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
**Frontend (5 tests + production build):**
```bash
cd frontend
npm test
npm run build
```

---

## 20. Design Decisions

- **Plain Python Dispatcher:** Keeps doctor retrieval deterministic and testable, preventing LLMs from hallucinating doctor IDs or querying multiple sources.
- **Database `UNIQUE(doctor_id, slot)` Constraint:** Guarantees concurrency-safe double-booking prevention even under simultaneous requests.
- **Sanitized Audit Logging:** Logs operational metadata (`route`, `priority`, `source_used`, `status`, `duration_ms`) without storing patient symptom descriptions or API keys.

---

## 21. HOW ONE-SOURCE-ONLY ROUTING IS TESTED

1. **Dependency Injection:** `Dispatcher(gp_source, specialist_source)` receives `ExcelGpSource` and `DbSpecialistSource` via constructor injection (and FastAPI `Depends` in routes).
2. **Mocked Sources:** Unit tests in `backend/tests/test_routing_and_dispatcher.py` pass `unittest.mock.MagicMock()` instances for both sources.
3. **Call-Count Assertions:**
   - `GENERAL`: asserts `gp_source.get_available_gp.assert_called_once()` and `specialist_source.get_specialist_by_specialty.assert_not_called()`.
   - `SPECIALIST`: asserts `specialist_source.get_specialist_by_specialty.assert_called_once_with(specialty)` and `gp_source.get_available_gp.assert_not_called()`.
4. **Emergency Zero-Source Behavior:** Asserts both `gp_source.get_available_gp.assert_not_called()` and `specialist_source.get_specialist_by_specialty.assert_not_called()`, with `source_used == "NONE"`.
5. **Missing-Doctor `REFER` Behavior:** When the selected source returns `None`, asserts `response_type == "REFER"` and asserts the other source's method was never called.

---

## 22. PROJECT COST BREAKDOWN

| Item | Cost |
|---|---|
| Python, FastAPI, SQLAlchemy, Pydantic, openpyxl, pytest | **₹0** (Open Source) |
| React 18, Vite, Vitest, React Testing Library, vite-plugin-pwa | **₹0** (Open Source) |
| SQLite (offline/local) & Neon Free PostgreSQL (online) | **₹0** |
| Cloudflare Pages (Frontend Hosting) & Render Free Tier (Backend) | **₹0** |
| GitHub & Docker / Docker Compose | **₹0** |
| OpenAI API (`OPENAI_API_KEY`) | **User's existing paid OpenAI API key** |
