"""Dynamic 30-day hospital scheduling, leave, holiday, and slot-hold service."""

from datetime import date, datetime, time, timedelta, timezone
import json
import secrets
from typing import Any, Optional
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, SlotHold
from app.models.doctor import DoctorLeave, HospitalHoliday, ScheduleSettings

_WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _parse_hhmm(value: str) -> Optional[time]:
    cleaned = (value or "").strip().upper()
    for fmt in ("%H:%M", "%I:%M %p"):
        try:
            return datetime.strptime(cleaned, fmt).time()
        except ValueError:
            continue
    return None


def _format_12h(t: time) -> str:
    return datetime.combine(date.today(), t).strftime("%I:%M %p")


def get_schedule_settings(db: Session) -> ScheduleSettings:
    """Return singleton ScheduleSettings row, creating defaults if missing."""
    row = db.execute(select(ScheduleSettings).where(ScheduleSettings.id == 1)).scalars().first()
    if row is None:
        row = ScheduleSettings(id=1, max_advance_days=30, min_notice_minutes=30, hold_ttl_seconds=300)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def release_expired_holds(db: Session) -> int:
    """Delete expired SlotHold rows."""
    now = datetime.now(timezone.utc)
    res = db.execute(delete(SlotHold).where(SlotHold.expires_at <= now))
    db.commit()
    return int(res.rowcount or 0)


def generate_slots_for_date(
    db: Session,
    *,
    doctor_id: str,
    target_date_str: str,
    branch: str = "Main Campus",
    working_days_json: str = '["Mon","Tue","Wed","Thu","Fri","Sat"]',
    working_hours_json: str = '{"start":"09:00","end":"17:00"}',
    break_timings_json: str = '[{"start":"13:00","end":"14:00"}]',
    duration_mins: int = 20,
    buffer_mins: int = 5,
    patient_id: Optional[str] = None,
) -> dict[str, Any]:
    """Generate real unbooked slots for a doctor on target_date_str within configured booking window."""
    try:
        target_d = date.fromisoformat(target_date_str.strip())
    except ValueError:
        return {"date": target_date_str, "available": False, "reason": "Invalid date format (YYYY-MM-DD).", "slots": []}

    settings = get_schedule_settings(db)
    today = datetime.now(timezone.utc).date()
    max_date = today + timedelta(days=settings.max_advance_days)
    if target_d < today:
        return {"date": target_date_str, "available": False, "reason": "Cannot book past dates.", "slots": []}
    if target_d > max_date:
        return {
            "date": target_date_str,
            "available": False,
            "reason": f"Bookings are allowed up to {settings.max_advance_days} days in advance.",
            "slots": [],
        }

    # Check holidays
    holiday = db.execute(
        select(HospitalHoliday).where(
            HospitalHoliday.holiday_date == target_date_str,
            HospitalHoliday.active.is_(True),
            HospitalHoliday.branch.in_(["ALL", branch]),
        )
    ).scalars().first()
    if holiday is not None:
        return {"date": target_date_str, "available": False, "reason": f"Hospital Holiday: {holiday.name}", "slots": []}

    # Check weekday
    try:
        working_days = json.loads(working_days_json)
    except (json.JSONDecodeError, TypeError):
        working_days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    day_abbr = _WEEKDAY_NAMES[target_d.weekday()]
    if day_abbr not in working_days:
        return {"date": target_date_str, "available": False, "reason": f"Doctor off on {day_abbr}.", "slots": []}

    # Check doctor leaves
    leaves = list(
        db.execute(
            select(DoctorLeave).where(
                DoctorLeave.doctor_id == doctor_id,
                DoctorLeave.active.is_(True),
                DoctorLeave.start_date <= target_date_str,
                DoctorLeave.end_date >= target_date_str,
            )
        ).scalars().all()
    )
    blocked_ranges: list[tuple[time, time]] = []
    for lv in leaves:
        if not lv.start_time or not lv.end_time:
            return {"date": target_date_str, "available": False, "reason": f"Doctor unavailable: {lv.reason}", "slots": []}
        st = _parse_hhmm(lv.start_time)
        et = _parse_hhmm(lv.end_time)
        if st and et:
            blocked_ranges.append((st, et))

    # Parse working hours & breaks
    try:
        wh = json.loads(working_hours_json)
        start_t = _parse_hhmm(wh.get("start", "09:00")) or time(9, 0)
        end_t = _parse_hhmm(wh.get("end", "17:00")) or time(17, 0)
    except (json.JSONDecodeError, TypeError, AttributeError):
        start_t, end_t = time(9, 0), time(17, 0)

    try:
        raw_breaks = json.loads(break_timings_json)
        for br in raw_breaks:
            bst = _parse_hhmm(br.get("start", ""))
            bet = _parse_hhmm(br.get("end", ""))
            if bst and bet:
                blocked_ranges.append((bst, bet))
    except (json.JSONDecodeError, TypeError, AttributeError):
        pass

    # Existing active bookings & active holds by other patients
    booked_slots = set(
        db.execute(
            select(Appointment.slot).where(
                Appointment.doctor_id == doctor_id,
                Appointment.appointment_date == target_date_str,
                Appointment.status.notin_(["CANCELLED", "RESCHEDULED"]),
            )
        ).scalars().all()
    )
    now_utc = datetime.now(timezone.utc)
    held_slots = set(
        db.execute(
            select(SlotHold.slot).where(
                SlotHold.doctor_id == doctor_id,
                SlotHold.appointment_date == target_date_str,
                SlotHold.expires_at > now_utc,
                SlotHold.patient_id != (patient_id or ""),
            )
        ).scalars().all()
    )

    step_mins = max(5, duration_mins) + max(0, buffer_mins)
    cur_dt = datetime.combine(target_d, start_t)
    end_dt = datetime.combine(target_d, end_t)
    min_allowed_dt = (
        datetime.combine(today, datetime.now().time()) + timedelta(minutes=settings.min_notice_minutes)
        if target_d == today
        else None
    )

    slots: list[str] = []
    while cur_dt + timedelta(minutes=max(5, duration_mins)) <= end_dt:
        slot_start = cur_dt.time()
        slot_end = (cur_dt + timedelta(minutes=max(5, duration_mins))).time()
        in_blocked = any(not (slot_end <= b_start or slot_start >= b_end) for b_start, b_end in blocked_ranges)
        too_soon = min_allowed_dt is not None and cur_dt < min_allowed_dt
        label = _format_12h(slot_start)
        if not in_blocked and not too_soon and label not in booked_slots and label not in held_slots:
            slots.append(label)
        cur_dt += timedelta(minutes=step_mins)

    return {
        "date": target_date_str,
        "available": len(slots) > 0,
        "reason": None if slots else "All slots booked or outside notice window.",
        "slots": slots,
    }


def hold_slot(
    db: Session,
    *,
    patient_id: str,
    doctor_id: str,
    appointment_date: str,
    slot: str,
) -> dict[str, Any]:
    """Reserve a slot temporarily while the patient completes confirmation."""
    release_expired_holds(db)
    settings = get_schedule_settings(db)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=settings.hold_ttl_seconds)
    token = secrets.token_urlsafe(16)

    # Check if already booked
    existing_appt = db.execute(
        select(Appointment.id).where(
            Appointment.doctor_id == doctor_id,
            Appointment.appointment_date == appointment_date,
            Appointment.slot == slot,
            Appointment.status.notin_(["CANCELLED", "RESCHEDULED"]),
        )
    ).first()
    if existing_appt is not None:
        return {"held": False, "message": f"Slot {slot} on {appointment_date} is already booked."}

    # Refresh own existing hold if same patient
    own_hold = db.execute(
        select(SlotHold).where(
            SlotHold.doctor_id == doctor_id,
            SlotHold.appointment_date == appointment_date,
            SlotHold.slot == slot,
            SlotHold.patient_id == patient_id,
        )
    ).scalars().first()
    if own_hold is not None:
        own_hold.expires_at = expires
        db.commit()
        return {"held": True, "hold_token": own_hold.hold_token, "expires_in_seconds": settings.hold_ttl_seconds}

    hold = SlotHold(
        doctor_id=doctor_id,
        appointment_date=appointment_date,
        slot=slot,
        patient_id=patient_id,
        hold_token=token,
        expires_at=expires,
    )
    try:
        db.add(hold)
        db.commit()
        return {"held": True, "hold_token": token, "expires_in_seconds": settings.hold_ttl_seconds}
    except IntegrityError:
        db.rollback()
        return {"held": False, "message": f"Slot {slot} on {appointment_date} is temporarily held by another patient."}
