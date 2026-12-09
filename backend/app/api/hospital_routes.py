"""Hospital management, patient intake, 30-day scheduling, GP Excel sync, and RBAC routes."""

from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.adapters.hospital_adapter import get_hospital_adapter
from app.api.routes import (
    _extract_staff_token,
    require_admin_role,
    require_patient_session,
    require_staff_role,
)
from app.config import Settings, get_settings
from app.database.session import get_db
from app.models.appointment import Appointment
from app.models.doctor import DoctorLeave, GeneralPhysician, HospitalHoliday
from app.models.notification import NotificationRecord
from app.models.patient import PatientProfile
from app.models.patient_session import PatientSession
from app.models.specialist import Specialist
from app.models.staff import StaffUser
from app.schemas.triage import (
    AdminAppointmentCreate,
    AdminAppointmentStatusUpdate,
    AppointmentRecord,
    AppointmentStatus,
    DoctorLeaveCreate,
    DoctorLeaveOut,
    GeneralPhysicianCreate,
    GeneralPhysicianOut,
    HolidayCreate,
    HolidayOut,
    PasswordChangeRequest,
    PatientProfileIn,
    PatientProfileOut,
    ScheduleSettingsUpdate,
    SlotHoldRequest,
)
from app.services.appointment_service import AppointmentService
from app.services.gp_sync_service import (
    export_gp_excel_bytes,
    get_reconciliation_report,
    import_gp_excel_bytes,
    sync_db_to_excel,
)
from app.services.logging_service import LoggingService
from app.services.notification_service import NotificationService
from app.services.patient_service import PatientService
from app.services.scheduling_service import (
    generate_slots_for_date,
    get_schedule_settings,
    hold_slot,
)
from app.services.staff_auth_service import StaffAuthService

hospital_router = APIRouter(prefix="/api", tags=["hospital-management"])


def require_operations_role(
    user: Optional[StaffUser] = Depends(require_staff_role),
) -> StaffUser:
    """Allow ADMIN, RECEPTIONIST, or DOCTOR (reject generic legacy token)."""
    if user is None or user.role not in {"ADMIN", "RECEPTIONIST", "DOCTOR"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authorized hospital staff role (ADMIN, RECEPTIONIST, or DOCTOR) required.",
        )
    return user


# --- Patient Intake & Notifications ---


@hospital_router.get("/patients/me")
def get_my_patient_profile(
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return the current session's registered patient profile, if completed."""
    profile = PatientService(db).get_profile(session.patient_id)
    if profile is None:
        return {"registered": False, "patient_id": session.patient_id, "profile": None}
    return {
        "registered": True,
        "patient_id": session.patient_id,
        "profile": PatientProfileOut.model_validate(profile).model_dump(),
    }


@hospital_router.post("/patients/me", response_model=PatientProfileOut)
def save_my_patient_profile(
    payload: PatientProfileIn,
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
) -> PatientProfileOut:
    """Save and validate mandatory patient intake details before booking."""
    try:
        profile = PatientService(db).upsert_profile(session.patient_id, **payload.model_dump())
        return PatientProfileOut.model_validate(profile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@hospital_router.get("/notifications/me")
def get_my_notifications(
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    """Return in-app notifications scoped strictly to the active patient session."""
    rows = NotificationService(db).list_patient_notifications(session.patient_id)
    return [
        {
            "id": r.id,
            "appointment_id": r.appointment_id,
            "channel": r.channel,
            "event_type": r.event_type,
            "title": r.title,
            "message": r.message,
            "delivery_status": r.delivery_status,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


# --- 30-Day Dynamic Scheduling & Slot Holds ---


@hospital_router.get("/schedule/policy")
def read_schedule_policy(db: Session = Depends(get_db)) -> dict[str, int]:
    """Return public hospital booking window policy (default 30 days)."""
    s = get_schedule_settings(db)
    return {
        "max_advance_days": s.max_advance_days,
        "min_notice_minutes": s.min_notice_minutes,
        "hold_ttl_seconds": s.hold_ttl_seconds,
    }


@hospital_router.get("/doctors/{doctor_type}/{doctor_id}/availability")
def get_doctor_date_availability(
    doctor_type: str,
    doctor_id: str,
    date: str = Query(..., min_length=8, max_length=16),
    x_patient_session: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Generate real unbooked slots for a doctor on a specific date within the 30-day window."""
    clean_type = doctor_type.strip().upper()
    if clean_type not in {"GENERAL", "SPECIALIST"}:
        raise HTTPException(status_code=422, detail="doctor_type must be GENERAL or SPECIALIST.")
    adapter = get_hospital_adapter(db, settings)
    info = adapter.get_doctor_schedule_info(doctor_id, clean_type)
    if info is None:
        raise HTTPException(status_code=404, detail="Active doctor not found.")
    return generate_slots_for_date(
        db,
        doctor_id=info["doctor_id"],
        target_date_str=date,
        branch=info["branch"],
        working_days_json=info["working_days"],
        working_hours_json=info["working_hours"],
        break_timings_json=info["break_timings"],
        duration_mins=info["duration_mins"],
        buffer_mins=info["buffer_mins"],
    )


@hospital_router.post("/slots/hold")
def hold_appointment_slot(
    payload: SlotHoldRequest,
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Temporarily hold a slot for a patient before final confirmation."""
    adapter = get_hospital_adapter(db, settings)
    candidate = adapter.find_doctor_by_id(payload.doctor_id, payload.doctor_type)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Active doctor not found.")
    return hold_slot(
        db,
        patient_id=session.patient_id,
        doctor_id=candidate.doctor_id,
        appointment_date=payload.appointment_date,
        slot=payload.slot,
    )


# --- Staff Password Change & Session Revocation ---


@hospital_router.post("/staff/change-password")
def staff_change_password(
    payload: PasswordChangeRequest,
    x_staff_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Allow authenticated staff/admin to rotate password and clear must_change_password."""
    tok = _extract_staff_token(x_staff_token, authorization)
    if not tok:
        raise HTTPException(status_code=401, detail="Staff authentication required.")
    svc = StaffAuthService(db)
    user = svc.validate_session(tok)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired staff session.")
    try:
        svc.change_password(user, payload.current_password, payload.new_password)
        return {"changed": True, "must_change_password": False}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@hospital_router.post("/staff/revoke-sessions")
def staff_revoke_all_sessions(
    x_staff_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Logout from all devices for the authenticated staff/admin user."""
    tok = _extract_staff_token(x_staff_token, authorization)
    if not tok:
        raise HTTPException(status_code=401, detail="Staff authentication required.")
    svc = StaffAuthService(db)
    user = svc.validate_session(tok)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired staff session.")
    revoked = svc.revoke_all_sessions(user.id)
    return {"revoked_sessions": revoked}


# --- Staff/Admin Dashboard & Reports ---


@hospital_router.get("/admin/dashboard")
def admin_dashboard_metrics(
    _staff: Optional[StaffUser] = Depends(require_staff_role),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Real database-backed hospital operational metrics (zero hardcoded figures)."""
    today_str = datetime.now(timezone.utc).date().isoformat()
    total_patients = int(db.execute(select(func.count(PatientProfile.id))).scalar() or 0)
    total_gps = int(db.execute(select(func.count(GeneralPhysician.id))).scalar() or 0)
    active_gps = int(db.execute(select(func.count(GeneralPhysician.id)).where(GeneralPhysician.active.is_(True))).scalar() or 0)
    total_specs = int(db.execute(select(func.count(Specialist.id))).scalar() or 0)
    active_specs = int(db.execute(select(func.count(Specialist.id)).where(Specialist.active.is_(True))).scalar() or 0)
    on_leave_today = int(
        db.execute(
            select(func.count(func.distinct(DoctorLeave.doctor_id))).where(
                DoctorLeave.active.is_(True),
                DoctorLeave.start_date <= today_str,
                DoctorLeave.end_date >= today_str,
            )
        ).scalar()
        or 0
    )

    today_appts = int(
        db.execute(select(func.count(Appointment.id)).where(Appointment.appointment_date == today_str)).scalar() or 0
    )
    upcoming_appts = int(
        db.execute(
            select(func.count(Appointment.id)).where(
                Appointment.appointment_date >= today_str,
                Appointment.status.in_(["PENDING", "CONFIRMED", "RESCHEDULED"]),
            )
        ).scalar()
        or 0
    )
    status_rows = db.execute(select(Appointment.status, func.count(Appointment.id)).group_by(Appointment.status)).all()
    by_status = {st: int(cnt) for st, cnt in status_rows}

    return {
        "total_patients": total_patients,
        "total_doctors": total_gps + total_specs,
        "total_general_physicians": total_gps,
        "total_specialists": total_specs,
        "active_doctors": active_gps + active_specs,
        "unavailable_doctors": on_leave_today,
        "today_appointments": today_appts,
        "upcoming_appointments": upcoming_appts,
        "pending_appointments": by_status.get("PENDING", 0),
        "confirmed_appointments": by_status.get("CONFIRMED", 0),
        "cancelled_appointments": by_status.get("CANCELLED", 0),
        "rescheduled_appointments": by_status.get("RESCHEDULED", 0),
        "completed_appointments": by_status.get("COMPLETED", 0),
        "no_show_appointments": by_status.get("NO_SHOW", 0),
    }


@hospital_router.get("/admin/reports/summary")
def admin_operational_report(
    period: str = Query(default="weekly", pattern="^(daily|weekly|monthly)$"),
    _staff: StaffUser = Depends(require_operations_role),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Server-side operational report by department, status, and Excel sync state."""
    days = 1 if period == "daily" else (7 if period == "weekly" else 30)
    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=days)
    dept_rows = db.execute(
        select(Appointment.department, func.count(Appointment.id))
        .where(Appointment.created_at >= cutoff_dt)
        .group_by(Appointment.department)
    ).all()
    status_rows = db.execute(
        select(Appointment.status, func.count(Appointment.id))
        .where(Appointment.created_at >= cutoff_dt)
        .group_by(Appointment.status)
    ).all()
    return {
        "period": period,
        "by_department": [{"department": d, "count": int(c)} for d, c in dept_rows],
        "by_status": {s: int(c) for s, c in status_rows},
        "excel_sync": get_reconciliation_report(db, settings.gp_excel_path),
    }


# --- Staff Appointment & Patient Management ---


@hospital_router.get("/admin/appointments", response_model=list[AppointmentRecord])
def admin_list_appointments(
    q: Optional[str] = Query(default=None, max_length=64),
    status_filter: Optional[str] = Query(default=None, alias="status", max_length=24),
    doctor_id: Optional[str] = Query(default=None, max_length=64),
    department: Optional[str] = Query(default=None, max_length=80),
    date_from: Optional[str] = Query(default=None, max_length=16),
    date_to: Optional[str] = Query(default=None, max_length=16),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _staff: StaffUser = Depends(require_operations_role),
    db: Session = Depends(get_db),
) -> list[AppointmentRecord]:
    """Server-side paginated & filtered appointment view for authorized hospital staff."""
    stmt = select(Appointment)
    if status_filter and status_filter.strip():
        stmt = stmt.where(Appointment.status == status_filter.strip().upper())
    if doctor_id and doctor_id.strip():
        stmt = stmt.where(Appointment.doctor_id == doctor_id.strip())
    if department and department.strip():
        stmt = stmt.where(func.lower(Appointment.department) == department.strip().lower())
    if date_from and date_from.strip():
        stmt = stmt.where(Appointment.appointment_date >= date_from.strip())
    if date_to and date_to.strip():
        stmt = stmt.where(Appointment.appointment_date <= date_to.strip())
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Appointment.booking_ref.ilike(like),
                Appointment.patient_id.ilike(like),
                Appointment.patient_name.ilike(like),
                Appointment.doctor_name.ilike(like),
            )
        )
    rows = db.execute(
        stmt.order_by(Appointment.id.desc()).offset(offset).limit(limit)
    ).scalars().all()
    return [AppointmentRecord.model_validate(r) for r in rows]


@hospital_router.post("/admin/appointments", response_model=AppointmentStatus)
def admin_create_appointment(
    payload: AdminAppointmentCreate,
    staff: StaffUser = Depends(require_operations_role),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AppointmentStatus:
    """Allow authorized receptionist/admin to create an appointment on behalf of a patient."""
    adapter = get_hospital_adapter(db, settings)
    candidate = adapter.find_doctor_by_id(payload.doctor_id, payload.doctor_type)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Active doctor not found.")
    booking = adapter.book_slot(
        patient_id=payload.patient_id.strip(),
        doctor=candidate,
        doctor_type=payload.doctor_type,
        selected_slot=payload.slot,
        appointment_date=payload.appointment_date,
        patient_name=payload.patient_name,
        patient_mobile=payload.patient_mobile,
        booking_source=f"STAFF:{staff.username}",
    )
    LoggingService(db).record(
        patient_id=payload.patient_id.strip(),
        route=payload.doctor_type,
        priority="NORMAL",
        source_used="EXCEL" if payload.doctor_type == "GENERAL" else "DB",
        doctor_id=payload.doctor_id,
        status="SUCCESS" if booking.booked else "FAILED",
        duration_ms=0,
        error_message=None if booking.booked else booking.message,
    )
    return booking


@hospital_router.patch("/admin/appointments/{appointment_id}/status", response_model=AppointmentRecord)
def admin_update_appointment_status(
    appointment_id: int,
    payload: AdminAppointmentStatusUpdate,
    staff: StaffUser = Depends(require_operations_role),
    db: Session = Depends(get_db),
) -> AppointmentRecord:
    """Update appointment status (COMPLETED, NO_SHOW, CANCELLED, CONFIRMED) with audit note."""
    row = db.execute(select(Appointment).where(Appointment.id == appointment_id)).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    row.status = payload.status
    if payload.status == "CANCELLED":
        row.active_slot_key = None
    if payload.notes:
        row.notes = f"[{staff.username}] {payload.notes.strip()}"
    db.commit()
    db.refresh(row)
    return AppointmentRecord.model_validate(row)


@hospital_router.get("/admin/patients", response_model=list[PatientProfileOut])
def admin_list_patients(
    q: Optional[str] = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _staff: StaffUser = Depends(require_operations_role),
    db: Session = Depends(get_db),
) -> list[PatientProfileOut]:
    """Search and paginate registered patient profiles."""
    rows = PatientService(db).list_patients(query=q, limit=limit, offset=offset)
    return [PatientProfileOut.model_validate(r) for r in rows]


# --- General Physicians (DB + Excel Sync) ---


@hospital_router.get("/admin/gps", response_model=list[GeneralPhysicianOut])
def admin_list_gps(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> list[GeneralPhysicianOut]:
    rows = db.execute(
        select(GeneralPhysician).order_by(GeneralPhysician.doctor_id.asc()).offset(offset).limit(limit)
    ).scalars().all()
    return [GeneralPhysicianOut.model_validate(r) for r in rows]


@hospital_router.post("/admin/gps")
def admin_create_or_update_gp(
    payload: GeneralPhysicianCreate,
    admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Save GP in DB first, then reliably synchronize to gp_doctors.xlsx."""
    doc_id = payload.doctor_id.strip().upper()
    existing = db.execute(
        select(GeneralPhysician).where(GeneralPhysician.doctor_id == doc_id)
    ).scalars().first()
    if existing is None:
        gp = GeneralPhysician(
            doctor_id=doc_id,
            name=payload.name.strip(),
            qualification=payload.qualification.strip(),
            department=payload.department.strip(),
            experience_years=payload.experience_years,
            contact_info=payload.contact_info,
            branch=payload.branch.strip(),
            consultation_fee=payload.consultation_fee,
            consultation_type=payload.consultation_type.strip(),
            consultation_duration_mins=payload.consultation_duration_mins,
            buffer_mins=payload.buffer_mins,
            available_days=payload.available_days.strip(),
            slot_times=payload.slot_times.strip(),
            description=payload.description.strip(),
            active=True,
            sync_version=1,
        )
        db.add(gp)
    else:
        gp = existing
        gp.name = payload.name.strip()
        gp.qualification = payload.qualification.strip()
        gp.department = payload.department.strip()
        gp.experience_years = payload.experience_years
        gp.contact_info = payload.contact_info
        gp.branch = payload.branch.strip()
        gp.consultation_fee = payload.consultation_fee
        gp.consultation_type = payload.consultation_type.strip()
        gp.consultation_duration_mins = payload.consultation_duration_mins
        gp.buffer_mins = payload.buffer_mins
        gp.available_days = payload.available_days.strip()
        gp.slot_times = payload.slot_times.strip()
        gp.description = payload.description.strip()
        gp.sync_version += 1
    db.commit()
    db.refresh(gp)

    sync_res = sync_db_to_excel(db, settings.gp_excel_path, triggered_by=admin.username)
    return {
        "doctor": GeneralPhysicianOut.model_validate(gp).model_dump(),
        "excel_sync": sync_res,
    }


@hospital_router.patch("/admin/gps/{doctor_id}/toggle")
def admin_toggle_gp(
    doctor_id: str,
    admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Soft-deactivate or reactivate a GP in DB and sync to Excel."""
    gp = db.execute(
        select(GeneralPhysician).where(GeneralPhysician.doctor_id == doctor_id.strip().upper())
    ).scalars().first()
    if gp is None:
        raise HTTPException(status_code=404, detail="General physician not found.")
    gp.active = not gp.active
    gp.sync_version += 1
    db.commit()
    db.refresh(gp)
    sync_res = sync_db_to_excel(db, settings.gp_excel_path, triggered_by=admin.username)
    return {
        "doctor": GeneralPhysicianOut.model_validate(gp).model_dump(),
        "excel_sync": sync_res,
    }


@hospital_router.post("/admin/gps/sync")
def admin_trigger_gp_sync(
    admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Manually synchronize GeneralPhysician DB table to gp_doctors.xlsx."""
    return sync_db_to_excel(db, settings.gp_excel_path, triggered_by=admin.username)


@hospital_router.get("/admin/gps/reconcile")
def admin_reconcile_gps(
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Return reconciliation status between DB GeneralPhysicians and gp_doctors.xlsx."""
    return get_reconciliation_report(db, settings.gp_excel_path)


@hospital_router.get("/admin/gps/export")
def admin_export_gps(
    admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> Response:
    """Download the current GP directory as an .xlsx spreadsheet."""
    content = export_gp_excel_bytes(db, triggered_by=admin.username)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="gp_doctors_export.xlsx"'},
    )


@hospital_router.post("/admin/gps/import")
async def admin_import_gps(
    file: UploadFile = File(...),
    admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Import and validate General Physicians from an uploaded .xlsx file."""
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="Only .xlsx Excel files are supported.")
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Excel file exceeds 5 MB limit.")
    try:
        return import_gp_excel_bytes(db, data, settings.gp_excel_path, triggered_by=admin.username)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# --- Doctor Leaves, Holidays, & Schedule Settings ---


@hospital_router.get("/admin/leaves", response_model=list[DoctorLeaveOut])
def admin_list_leaves(
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> list[DoctorLeaveOut]:
    rows = db.execute(select(DoctorLeave).order_by(DoctorLeave.id.desc()).limit(100)).scalars().all()
    return [DoctorLeaveOut.model_validate(r) for r in rows]


@hospital_router.post("/admin/leaves")
def admin_create_leave(
    payload: DoctorLeaveCreate,
    admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Mark a doctor unavailable and surface any affected existing appointments."""
    leave = DoctorLeave(
        doctor_id=payload.doctor_id.strip(),
        doctor_type=payload.doctor_type,
        start_date=payload.start_date.strip(),
        end_date=payload.end_date.strip(),
        start_time=payload.start_time.strip() if payload.start_time else None,
        end_time=payload.end_time.strip() if payload.end_time else None,
        reason=payload.reason.strip(),
        leave_type=payload.leave_type.strip(),
        active=True,
        created_by=admin.username,
    )
    db.add(leave)
    db.commit()
    db.refresh(leave)

    affected = db.execute(
        select(Appointment).where(
            Appointment.doctor_id == leave.doctor_id,
            Appointment.appointment_date >= leave.start_date,
            Appointment.appointment_date <= leave.end_date,
            Appointment.status.in_(["PENDING", "CONFIRMED", "RESCHEDULED"]),
        )
    ).scalars().all()
    return {
        "leave": DoctorLeaveOut.model_validate(leave).model_dump(),
        "affected_appointments": [AppointmentRecord.model_validate(a).model_dump() for a in affected],
    }


@hospital_router.patch("/admin/leaves/{leave_id}/toggle", response_model=DoctorLeaveOut)
def admin_toggle_leave(
    leave_id: int,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> DoctorLeaveOut:
    row = db.execute(select(DoctorLeave).where(DoctorLeave.id == leave_id)).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Leave record not found.")
    row.active = not row.active
    db.commit()
    db.refresh(row)
    return DoctorLeaveOut.model_validate(row)


@hospital_router.get("/admin/holidays", response_model=list[HolidayOut])
def admin_list_holidays(
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> list[HolidayOut]:
    rows = db.execute(select(HospitalHoliday).order_by(HospitalHoliday.holiday_date.asc())).scalars().all()
    return [HolidayOut.model_validate(r) for r in rows]


@hospital_router.post("/admin/holidays", response_model=HolidayOut)
def admin_create_holiday(
    payload: HolidayCreate,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> HolidayOut:
    row = HospitalHoliday(
        holiday_date=payload.holiday_date.strip(),
        branch=payload.branch.strip() or "ALL",
        name=payload.name.strip(),
        active=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return HolidayOut.model_validate(row)


@hospital_router.delete("/admin/holidays/{holiday_id}")
def admin_delete_holiday(
    holiday_id: int,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    row = db.execute(select(HospitalHoliday).where(HospitalHoliday.id == holiday_id)).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Holiday not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True}


@hospital_router.patch("/admin/schedule-policy")
def admin_update_schedule_policy(
    payload: ScheduleSettingsUpdate,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    row = get_schedule_settings(db)
    row.max_advance_days = payload.max_advance_days
    row.min_notice_minutes = payload.min_notice_minutes
    row.hold_ttl_seconds = payload.hold_ttl_seconds
    db.commit()
    return {
        "max_advance_days": row.max_advance_days,
        "min_notice_minutes": row.min_notice_minutes,
        "hold_ttl_seconds": row.hold_ttl_seconds,
    }
