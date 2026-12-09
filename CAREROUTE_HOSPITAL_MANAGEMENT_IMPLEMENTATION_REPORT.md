# CareRoute — Hospital Management & AI Agent Implementation Report

**Date:** 2026-12-09  
**Scope:** Phases 1–17 Hospital Production Engineering Implementation & Verification

---

## 1. Initial Audit Findings (Phase 1 Baseline)
Before changes, the repository had a working conversational AI triage core (`AgentOrchestrator`), deterministic `EmergencySafetyChecker`, SHA-256 `PatientSession` isolation, PBKDF2 `StaffUser` IAM, `HospitalKnowledgeService`, and `94` passing backend tests. Key hospital gaps identified:
1. **Patient Intake:** No `patients` table or mandatory registration gate before booking.
2. **Multi-Doctor Choice:** `search_general_physicians` and `search_specialists` returned only 1 doctor, with no rejection/exclusion flow (`exclude_doctor_ids`).
3. **30-Day Dynamic Scheduling:** Slots were static time strings without date-based generation, 30-day advance window, holidays, doctor leave, temporary slot holds, or booking references.
4. **General Physicians DB + Excel Sync:** GPs existed only in `gp_doctors.xlsx`, with no `general_physicians` DB table or durable DB↔Excel sync/reconciliation.
5. **Granular RBAC & Argon2id:** Only `STAFF`/`ADMIN` roles existed, without Argon2id hashing, `must_change_password`, or full operational portal tabs (Overview, Appointments, Patients, GPs, Schedules & Leave, Reports).
6. **Notifications:** No `notifications` table or honest delivery-status tracking.

---

## 2. Implemented Functionality

### Phase 2 — Mandatory Patient Intake Before Booking
- Added `PatientProfile` (`patients` table) and `PatientService` (`backend/app/services/patient_service.py`) validating `full_name`, `age` / `date_of_birth`, `mobile` (10–15 digits), optional `email`/`gender`/`existing_mrn`, and mandatory `guardian_name` for minors (`age < 18`).
- Enforced intake gate in `PolicyControlledToolGateway.execute("propose_appointment_booking")` (`patient_profile_required=True`) and in `TriageResult.jsx` before `Confirm Appointment` is enabled.

### Phase 3 — Multiple Doctor Recommendations & Rejection Handling
- Updated `LocalHospitalAdapter.find_general_physicians()` and `find_specialists()` (`backend/app/adapters/hospital_adapter.py`) to return up to 5 eligible doctors with `department`, `experience_years`, `branch`, `consultation_fee`, `consultation_type`, `consultation_duration_mins`, and live date-filtered slots.
- Added `exclude_doctor_ids` to `SearchGpArgs` / `SearchSpecialistsArgs` and `Show other doctors` in `TriageResult.jsx`.

### Phase 4 & 6 — 30-Day Dynamic Scheduling, Slot Holds, Leave & Holidays
- Implemented `backend/app/services/scheduling_service.py`:
  - Generates real slots from `working_days`, `working_hours`, `break_timings`, `consultation_duration_mins`, `buffer_mins`, `min_notice_minutes`, `HospitalHoliday`, `DoctorLeave`, active `Appointment` rows, and active `SlotHold` rows within `max_advance_days` (default `30`, configurable via `PATCH /api/admin/schedule-policy`).
  - Added temporary `SlotHold` (`POST /api/slots/hold`) with TTL expiration and `idempotency_key` + `booking_ref` (`CR-YYYYMMDD-XXXX`) on `AppointmentService`.
  - Preserved `CANCELLED` and `RESCHEDULED` rows for audit/dashboard counts while freeing `active_slot_key` atomically.
  - Marking doctor leave (`POST /api/admin/leaves`) immediately surfaces `affected_appointments` for staff action without silently dropping bookings.

### Phase 7 — General Physicians: DB + Excel Reliable Synchronization
- Added `GeneralPhysician` and `ExcelSyncLog` (`backend/app/models/doctor.py`) and `backend/app/services/gp_sync_service.py`:
  - DB transaction is committed first, followed by serialized (`threading.Lock`), timestamped-backup + atomic `os.replace` writes to `gp_doctors.xlsx`.
  - Failures are recorded in `ExcelSyncLog(status="FAILED")` and returned as actionable warnings (`synced: False`) without losing the DB commit.
  - Added `/api/admin/gps`, `/api/admin/gps/sync`, `/api/admin/gps/reconcile`, `/api/admin/gps/export`, and `/api/admin/gps/import` (up to 5 MB `.xlsx`).

### Phase 8, 9 & 12 — Staff/Admin Portal, Argon2id IAM & Notifications
- Upgraded `staff_auth_service.py` to **Argon2id** (`argon2-cffi 25.1.0`) with transparent PBKDF2 legacy verification, `must_change_password` first-login enforcement (`POST /api/staff/change-password`), `POST /api/staff/revoke-sessions`, and roles `ADMIN`, `RECEPTIONIST`, `DOCTOR`, `STAFF`.
- Expanded `AuditLogsPage.jsx` with `Overview` (real DB counts), `Appointments`, `Patients`, `Reports`, `GPs (DB+Excel)`, `Specialists`, `Schedules & Leave`, `Audit Logs`, `Staff Accounts`, `AI Usage`, and `Hospital KB`.
- Added `NotificationService` (`notifications` table) recording `IN_APP` `DELIVERED` notifications and honestly reporting `NOT_CONFIGURED` for unconfigured external SMS/Email channels.

---

## 3. Files Added & Modified
- **New Backend Files:** `backend/app/models/{patient,doctor,notification}.py`, `backend/app/services/{gp_sync_service,scheduling_service,patient_service,notification_service}.py`, `backend/app/api/hospital_routes.py`, `backend/alembic/versions/16361303b979_hospital_full_schema.py`, `backend/tests/test_hospital_phase16.py`.
- **Updated Backend Files:** `backend/requirements.txt`, `backend/alembic/env.py`, `backend/app/database/session.py`, `backend/app/models/{__init__,specialist,appointment,staff}.py`, `backend/app/schemas/triage.py`, `backend/app/adapters/hospital_adapter.py`, `backend/app/services/{appointment_service,staff_auth_service,tool_gateway,agent_orchestrator}.py`, `backend/app/api/routes.py`, `backend/app/main.py`, `backend/scripts/create_staff_user.py`.
- **Updated Frontend Files:** `frontend/src/services/api.js`, `frontend/src/App.jsx`, `frontend/src/components/{TriageResult,MyAppointmentsPage,AuditLogsPage}.jsx`, `frontend/src/__tests__/App.test.jsx`.

---

## 4. Verification Results
- **Alembic Migrations:** `alembic upgrade head` (`16361303b979_hospital_full_schema.py`) and `alembic check` passed (`No new upgrade operations detected.`).
- **Backend Automated Suite:** `pytest -v` passed **99/99** tests (`99 passed, 2 warnings in 18.57s`), including `test_hospital_phase16.py` covering minor/guardian intake, multi-doctor exclusion, 30-day window + holidays + leave + slot holds + idempotency, DB↔Excel sync + failure handling, Argon2id rotation, and `RECEPTIONIST` vs `ADMIN` RBAC.
- **Frontend Automated Suite & Build:** `npm test` passed **5/5** tests and `npm run build` succeeded (`219.92 kB` JS / `64.40 kB` gzip).

---

## 5. Production Go / No-Go Assessment
- **Engineering Status:** All requested hospital workflows, DB migrations, RBAC controls, DB↔Excel synchronization, and automated tests are implemented and verified.
- **Final Hospital Production Decision:** **NO-GO** for live patient deployment until external non-code governance items are signed off:
  1. Qualified clinician review & approval of `EmergencySafetyChecker` rules, specialty routing, and Hindi copy.
  2. Independent external penetration test against staging PostgreSQL deployment.
  3. India DPDP legal/privacy review and AI vendor Data Processing Agreement (plus live `OPENAI_API_KEY` verification if OpenAI is enabled).
  4. Initial `admin` bootstrap with a deployment-specific strong password (`create_staff_user.py --must-change-password`) and managed PostgreSQL with TLS/encryption at rest.
