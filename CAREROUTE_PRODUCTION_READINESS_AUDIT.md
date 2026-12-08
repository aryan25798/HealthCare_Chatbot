# CareRoute — Complete Production Readiness Audit & Go/No-Go Assessment

**Audit Date:** 2026-12-08  
**Final Decision:** **NO-GO (for immediate real-patient hospital production)**  
**Recommended Next Milestone:** **Staging / Clinical Pilot** once the **Blockers** in Section A & K are resolved.

---

## A. Executive Summary

- **Current System Condition:** CareRoute is a well-structured, functioning healthcare navigation web application featuring a conversation-first React 18 PWA frontend, a hardened FastAPI backend, deterministic emergency safety screening, OpenAI & Google Gemini multi-turn tool-calling orchestration, strict one-source-only doctor lookup (`gp_doctors.xlsx` vs. SQLite/PostgreSQL `specialists`), transactional appointment booking with double-booking protection, and a policy-enforced MCP server.
- **Production Readiness:** **Not ready for unassisted real-patient hospital production (`NO-GO`).** While local/dev functionality, automated tests (88 backend + 5 frontend), 10k–100k synthetic DB benchmarks, and browser responsive checks pass, **essential hospital production prerequisites remain incomplete**:
  1. **No external HIS/EHR/appointment integration** (doctors/appointments run on local Excel + SQLite rather than live hospital scheduling).
  2. **No per-user staff/admin authentication or RBAC** (staff logs rely on a single shared `STAFF_API_TOKEN` with no user accounts, password hashing, or audit attribution per staff member).
  3. **No independent clinical sign-off** on emergency rules, specialty routing, or Hindi/English translations.
  4. **No independent penetration test** or formal **India DPDP privacy/legal approval**.
  5. **OpenAI live API key** was not provided in this environment (verified via mocks only; **Gemini `gemini-2.5-flash` was verified live**).

---

## B. Complete Architecture & Integration Report

```text
Patient Browser (React 18 PWA, 100dvh)
  ↓ HTTPS + X-Patient-Session
FastAPI Security Middleware (32 KB limit, rate limit, X-Request-ID, no-store, security headers)
  ↓
Deterministic EmergencySafetyChecker (runs BEFORE AI & MCP; 112 / 108 escalation)
  ↓ (if non-emergency)
AgentOrchestrator (OpenAI Chat Completions OR Google Gemini GenAI, multi-turn history)
  ↓
PolicyControlledToolGateway / MCP Server (allowlisted tools, schema validation, sanitization)
  ↓
Single-Source Doctor Lookup (ExcelGpSource OR DbSpecialistSource — never both)
  ↓
AppointmentService (transactional SQL, UNIQUE(doctor_id, slot)) & LoggingService (no symptom text)
```

| Integration | Classification | Evidence |
|---|---|---|
| Google Gemini (`gemini-2.5-flash`) | **Implemented & verified against actual service** | Verified live in browser (`POST /api/converse/stream`, tool calls to `search_specialists` + `check_appointment_availability`) |
| OpenAI (`gpt-4o-mini`) | **Implemented but only mock-verified** | Verified in `test_agentic_orchestrator.py` and `test_routing_and_dispatcher.py`; live `OPENAI_API_KEY` not configured |
| MCP Server (`backend/mcp_server.py`) | **Implemented & unit-tested** | `mcp>=1.2.0` FastMCP tools verified in `test_mcp_server.py` (including `MCP_AUTH_TOKEN` & `staff_token`) |
| GP Directory (`gp_doctors.xlsx`) | **Implemented & verified (local synthetic data)** | 100 synthetic GPs via `openpyxl` |
| Specialist & Appointment DB (SQLite) | **Implemented & verified (local synthetic data)** | 100 synthetic specialists, `UNIQUE(doctor_id, slot)` |
| Hospital HIS / EHR / SMS / OTP | **Missing** | No external hospital adapter or patient OTP verification |
| Per-User Staff / Admin IAM | **Partially implemented** | Shared `STAFF_API_TOKEN` for `/api/logs`; no per-user accounts or admin CRUD UI |

---

## C. Complete Database Audit

Discovered tables in SQLite (`backend/data/triage.db`):

| Table | Purpose | Current Dev / Benchmark Volume | Indexes | Optimizations Applied |
|---|---|---|---|---|
| `specialists` | Specialist doctor directory | 100 live / 10,000 benchmark | `PK(id)`, `ix_specialists_active_specialty`, `ix_specialists_active_lower_spec(active, lower(specialty), id)` | Replaced full-table scan in `_find_specialist_by_id` with O(1) `SP<id>` PK lookup; added functional index eliminating `USE TEMP B-TREE FOR ORDER BY` |
| `appointments` | Confirmed patient bookings | Benchmark: 50,000 | `PK(id)`, `uq_appointment_doctor_slot(doctor_id, slot)`, `ix_appointments_patient_created(patient_id, created_at)` | Added composite `(patient_id, created_at)` index + server-side pagination (`limit`, `offset`) |
| `conversation_messages` | Per-patient multi-turn chat history | Benchmark: 100,000 | `PK(id)`, `ix_conversation_patient_id_pk(patient_id, id)` | Added composite `(patient_id, id)` index; bounded `max_history=20` |
| `triage_log` | Sanitized operational audit log | Benchmark: 25,000 | `PK(id)`, `ix_triage_log_patient_ts(patient_id, timestamp)` | Added composite `(patient_id, timestamp)` index + server-side pagination (`limit`, `offset`) |
| `patient_sessions` | Server-side session isolation | Tested via API | `PK(token_hash)`, `ix_patient_sessions_active_expires(active, expires_at)` | Stores SHA-256 `token_hash` only; added `(active, expires_at)` index & startup expired-session cleanup |
| `staff_users` & `staff_sessions` | Per-user Staff/Admin IAM & sessions | 1 live `ADMIN` + tests | `PK(id)`, `ix_staff_users_username`, `ix_staff_sessions_active_expires` | PBKDF2-HMAC-SHA256 (310,000 iters), 5-attempt 15-min lockout, SHA-256 session tokens |
| `ai_usage_log` | AI provider/token/latency telemetry | Tested via API | `PK(id)`, `ix_ai_usage_ts(timestamp)`, `ix_ai_usage_log_patient_id` | Tracks provider, model, prompt/completion tokens, latency, and success status |

- **Schema Migrations:** Alembic configured in `backend/alembic/` (`alembic.ini`, `env.py`, baseline revision `9823b8dbfbce_initial_schema.py`); verified `alembic upgrade head` and `alembic check`.

---

## D. Complete Defect Register

| ID | Module | Severity | Description & Root Cause | Fix Status & Evidence |
|---|---|---|---|---|
| **DEF-01** | API / Auth | **CRITICAL** | `GET /api/logs` was unauthenticated (hospital-wide IDOR) | **Fixed:** Added `require_staff_role` (`401`/`403`) + moved UI to `/staff`; verified in `test_api_appointments_logging.py` & `test_security_and_sessions.py` |
| **DEF-02** | Tool Gateway | **HIGH** | `_find_gp_by_id` passed `str` instead of `Path` to `ensure_sample_gp_excel`, causing `500` on GP booking | **Fixed:** Converted to `Path(...)` in `tool_gateway.py` & `excel_gp_source.py`; verified by GP/Specialist booking tests |
| **DEF-03** | AI Agent | **HIGH** | Frontend intercepted every message with a canned form; backend routed single-turn without history | **Fixed:** Built `ConversationManager`, `AgentOrchestrator`, and `/api/converse/stream`; verified live with Gemini |
| **DEF-04** | Database | **HIGH** | `_find_specialist_by_id` scanned all active specialists; missing composite indexes & pagination | **Fixed:** O(1) PK lookup, 5 composite/functional indexes, `limit`/`offset` pagination |
| **DEF-05** | Frontend UX | **MEDIUM** | Permanent 3-column dashboard, exposed provider dropdown & staff logs to patients, `320px` header overlap | **Fixed:** Conversation-first `100dvh` layout, contextual Care Summary drawer, `/staff` isolation, verified across `320px–1920px` |
| **DEF-06** | Auth / IAM | **CRITICAL** | Staff authentication used a single shared `STAFF_API_TOKEN` instead of individual staff/admin accounts | **Fixed:** Implemented `StaffUser` (PBKDF2-HMAC-SHA256, 310k iters, 5-attempt 15-min lockout) & `StaffSession` RBAC (`STAFF`/`ADMIN`), `/api/staff/*`, `/api/admin/*`, and `/staff`/`/admin` portal; verified in `test_staff_admin_iam.py` & live Chromium QA |
| **DEF-07** | Kiosk / Physical | **HIGH (Info)** | Kiosk UI was removed per user request; shared-device OS lockdown not applicable without kiosk mode | **Documented:** Personal-device mode only |

---

## E. AI and MCP Report

- **Live Provider Verification:** `gemini-2.5-flash` verified live over `/api/converse/stream` (greetings, CareRoute Q&A, clarifying questions, multi-turn context, `search_specialists`, `check_appointment_availability`).
- **Transparent Failure Handling:** Unconfigured `openai` returned HTTP `503` cleanly with no silent rule-based fallback.
- **Token Usage Tracking:** Both OpenAI (`completion.usage`) and Gemini (`usage_metadata.prompt_token_count` / `candidates_token_count`) are extracted into `ConverseResponse.token_usage`.
- **MCP Security:** `mcp_server.py` enforces `MCP_AUTH_TOKEN`, `staff_token` for audit logs, allowlisted tools only, and strict one-source-only routing.

---

## F. Security & Privacy Report

- **Implemented Controls:** Per-user Staff/Admin IAM (`StaffUser` + `StaffSession` with PBKDF2-HMAC-SHA256 and 5-attempt 15-min lockout, plus RBAC `STAFF`/`ADMIN`), SHA-256 hashed patient session tokens with startup expired-session cleanup, automated data retention & purge (`RetentionService`, `DATA_RETENTION_DAYS`, startup purge + `POST /api/admin/retention/run`), cross-patient IDOR protection (`403` on mismatched `patient_id`), `Cache-Control: no-store` on `/api/*`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, 32 KB POST size cap (`413`), sliding-window rate limiting (`429`), `X-Request-ID`, `pip check` (0 broken requirements), `npm audit --omit=dev` (0 vulnerabilities), and bundle scan confirming **0 secrets** in `frontend/dist/assets/*.js`.
- **Remaining Privacy/Security Gaps:** Local dev uses SQLite (unencrypted at rest; PostgreSQL driver `psycopg[binary]` is installed for encrypted managed PostgreSQL in production); DPDP consent wording and AI vendor DPA require legal review.

---

## G. Clinical Safety Report

- `EmergencySafetyChecker.check_text` runs deterministically before AI/MCP and cannot be downgraded.
- Clinical red-flag patterns, specialty rules, and Hindi translations (`translations.js`) have **not** been signed off by qualified clinicians.

---

## H. UI/UX & Responsive Report

- Verified in headless Chromium across `320x640`, `375x812`, `768x1024`, `1024x768`, `1366x768`, and `1920x1080` with **zero** page-level vertical scroll, **zero** horizontal overflow, **zero** header overlaps, and **zero** clipped controls (screenshot evidence: `final_step_178.png` and `final_step_164.png` in conversation `browser_evidence`).

---

## I. Performance & Scalability Report (Measured Synthetic SQLite Benchmark)

Measured on isolated temporary SQLite database (`bench.py`, 100 iterations per query):

| Workload | Dataset Size | Median (ms) | p95 (ms) | p99 (ms) | Query Plan |
|---|---|---|---|---|---|
| Specialist lookup (`neurology`) | 10,000 rows | 6.960 | 17.744 | 21.198 | `SEARCH USING INDEX ix_specialists_active_lower_spec` (no temp B-tree) |
| Conversation history (`limit=20`) | 100,000 rows | 0.370 | 0.515 | 2.028 | `SEARCH USING INDEX ix_conversation_messages_patient_id` |
| Patient appointments (`limit=50`) | 50,000 rows | 0.333 | 0.485 | 1.334 | `SEARCH USING INDEX ix_appointments_patient_created` |
| Audit logs (`limit=50`) | 25,000 rows | 0.342 | 0.532 | 1.887 | `SEARCH USING INDEX ix_triage_log_patient_ts` |

- **Frontend Bundle:** `npm run build` produced `185.09 kB` JS (`57.79 kB` gzip) and `13.44 kB` CSS (`3.47 kB` gzip).

---

## J. Deployment Report

- Local dev (`uvicorn` + Vite), Docker Compose (`docker-compose.yml`), and Render + Neon + Cloudflare Pages blueprints are present.
- For real hospital production: use managed PostgreSQL (encrypted at rest, automated backups), HTTPS reverse proxy, private network segmentation for DB/MCP, and `REQUIRE_PATIENT_SESSION=true`.

---

## K. Final Approval Checklist & Decision

- **Implemented & Automated-Tested:** `pytest -v` (**91 passed**), `pip check` (0 broken requirements), `npm audit --omit=dev` (0 vulnerabilities), `npm test` (**5 passed**), `npm run build` (succeeded), Alembic `upgrade head` & `check` (verified), `RetentionService` + `POST /api/admin/retention/run` (verified), `psycopg[binary]` PostgreSQL driver installed, `HospitalBookingAdapter` interface (`backend/app/adapters/hospital_adapter.py`), synthetic DB benchmark (10k–100k rows), and `frontend/dist` secret scan.
- **Verified Against Actual External/Live Services:** Google Gemini (`gemini-2.5-flash`) live multi-turn + tool calling; live `/admin` Staff & Admin Portal (`Audit Logs`, `Specialists`, `Staff Accounts`, `AI Usage`, Sign In/Sign Out) verified in Chromium with zero console/4xx/5xx errors.
- **Awaiting Live External Verification:** OpenAI live API key test, external hospital HIS/EHR/SMS integration.
- **Awaiting Formal Sign-Off (Production Blockers):** Independent penetration test, qualified clinical safety sign-off, and India DPDP legal/privacy approval.

### Final Decision: **NO-GO** for immediate real-patient hospital production until the blockers in Section K are completed.
