# CareRoute — Architecture, Security, Deployment & Governance

> **Important Notice:** CareRoute is a healthcare navigation and triage decision-support system. It is **not** a medical diagnosis tool and is **not** clinically validated or certified as a medical device. Obtain qualified clinical, security, and privacy/legal approval before real patient use.

---

## 1. Phase 0 Audit & Remediation Summary

| Severity | Finding (Pre-Hardening) | Remediation Implemented | Status |
|---|---|---|---|
| **Critical** | `GET /api/logs` was publicly accessible without authentication (IDOR / hospital-wide log exposure) | Added `require_staff_role` (`X-Staff-Token` / `Bearer`) and moved Staff Logs to an authenticated Staff Portal hidden in Kiosk mode | Fixed & Tested |
| **High** | No server-side patient session isolation; `localStorage` persisted `patient_id` on shared devices | Added `patient_sessions` table, `POST/GET/DELETE /api/sessions`, `X-Patient-Session` scoping, and Kiosk mode ephemeral state + auto-reset | Fixed & Tested |
| **High** | Cross-patient appointment/chat spoofing possible via arbitrary `patient_id` | Enforced `request.patient_id == session.patient_id` (`403` on mismatch) and added scoped `GET /api/appointments/me` | Fixed & Tested |
| **High** | No rate limiting, request size limit, correlation ID, or security headers | Added 32 KB POST limit (`413`), sliding-window rate limiter (`429`), `X-Request-ID`, `Cache-Control: no-store` on `/api/*`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` | Fixed & Tested |
| **High** | MCP server had no client authentication token or staff gate on logs | Added `MCP_AUTH_TOKEN` verification (`_authorize_mcp`) and `staff_token` enforcement on `get_audit_logs_readonly` | Fixed & Tested |
| **Medium** | Emergency numbers hardcoded; patients could not select specific available slots | Added `EMERGENCY_NUMBER`, `AMBULANCE_NUMBER`, unbooked `available_slots` on `DoctorInfo`, and `selected_slot` booking | Fixed & Tested |

---

## 2. System Architecture

```mermaid
flowchart LR
    P[Patient: Personal Device or Kiosk] --> FE[React 18 PWA]
    FE -->|HTTPS + X-Patient-Session| API[FastAPI Security Middleware]
    API --> SESS[SessionService: Personal / Kiosk TTL]
    API --> ESE[Deterministic EmergencySafetyChecker]
    ESE -->|Emergency| DISP[Strict One-Source Dispatcher]
    ESE -->|Non-Emergency| AI[HybridTriageRouter: OpenAI / Gemini -> RuleBased Fallback]
    AI --> DISP
    DISP -->|EMERGENCY| NONE[Zero Doctor Sources]
    DISP -->|GENERAL| XLS[ExcelGpSource: gp_doctors.xlsx]
    DISP -->|SPECIALIST| DB[(SQLite / PostgreSQL)]
    XLS --> APPT[AppointmentService: UNIQUE doctor_id+slot]
    DB --> APPT
    MCP[Authenticated MCP Server] --> ESE
    MCP --> DISP
    MCP --> APPT
```

---

## 3. Deployment Topologies (Phase 11)

### A. Local Development
- Backend: `cd backend && .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
- Frontend: `cd frontend && npm run dev -- --host 127.0.0.1 --port 5173`

### B. Personal-Device Online Deployment (Hospital-Controlled or Verified Free-Tier)
- **Transport:** Terminate TLS (HTTPS) at a reverse proxy (Nginx / Caddy / Cloudflare) in front of FastAPI (`uvicorn`).
- **Database:** Never use SQLite on an ephemeral container filesystem. Use **PostgreSQL** (`DATABASE_URL=postgresql+psycopg://...`) with automated daily encrypted backups and point-in-time recovery.
- **Secrets:** Store `OPENAI_API_KEY`, `GEMINI_API_KEY`, `STAFF_API_TOKEN`, and `MCP_AUTH_TOKEN` in server-side secret storage; set `REQUIRE_PATIENT_SESSION=true` and strict `CORS_ORIGINS`.

### C. Hospital Kiosk Deployment
- Launch browser in locked-down kiosk mode (`?mode=kiosk`) on a managed OS profile (e.g., Windows Assigned Access / ChromeOS Managed Guest Session / Linux kiosk shell) with OS-level restrictions on DevTools, downloads, and navigation.
- Set `KIOSK_IDLE_TIMEOUT_SECONDS=180` (or lower per hospital policy). CareRoute automatically clears in-memory state and calls `DELETE /api/sessions/current` on timeout or **End Session**.

### D. Offline Local Deployment
- Set `LLM_ENABLED=false` and empty API keys in `backend/.env`.
- Run FastAPI locally with local SQLite (`./data/triage.db`) and `gp_doctors.xlsx`, plus built PWA (`npm run build && npm run preview`).
- Emergency detection and rule-based routing operate with zero internet connectivity.

---

## 4. Privacy & Governance (Phase 12 — India DPDP Readiness Notes)

- **Purpose & Data Minimization:** Collects only minimum intake details (`patient_id`, `age`, `gender`, `days_suffering`, `other_diseases`, `problem`). Audit logs (`triage_log`) **do not** store full symptom text or API keys.
- **AI Vendor Handling:** Only symptom text, age, gender, duration, and comorbidities (never `patient_id` or names) are sent to OpenAI/Gemini when online AI is enabled. Review vendor data-retention/zero-data-retention agreements before clinical use.
- **Retention & Deletion:** Define hospital retention schedules for `appointments`, `patient_sessions`, and `triage_log`, and establish a Data Principal grievance/deletion workflow per India's **Digital Personal Data Protection (DPDP) Act**.
- **Clinical Governance:** Emergency keywords (`EmergencySafetyChecker`), specialty routing rules, and multilingual translations (`frontend/src/i18n/translations.js`) must be reviewed and signed off by qualified hospital clinicians before patient deployment.
