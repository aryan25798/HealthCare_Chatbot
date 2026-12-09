"""Transactional appointment booking service with double-booking prevention and full lifecycle."""

from datetime import datetime, timezone
import secrets
from typing import Optional
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, SlotHold
from app.schemas.triage import AppointmentStatus, DoctorCandidate
from app.services.notification_service import NotificationService


def _generate_booking_ref() -> str:
    today_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CR-{today_tag}-{secrets.token_hex(2).upper()}"


class AppointmentService:
    """Manages appointment booking, holds, rescheduling, cancellation, and status updates."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_unbooked_slots(
        self, doctor: DoctorCandidate, appointment_date: Optional[str] = None
    ) -> list[str]:
        """Return actual unbooked slots for the given doctor (optionally scoped by date)."""
        if not doctor.available_slots:
            return []
        stmt = select(Appointment.slot).where(
            Appointment.doctor_id == doctor.doctor_id,
            Appointment.status.notin_(["CANCELLED", "RESCHEDULED"]),
        )
        if appointment_date is not None:
            stmt = stmt.where(Appointment.appointment_date == appointment_date)
        booked_slots = set(self.db.execute(stmt).scalars().all())
        return [slot for slot in doctor.available_slots if slot not in booked_slots]

    def get_patient_appointments(
        self, patient_id: str, limit: int = 50, offset: int = 0
    ) -> list[Appointment]:
        """Return paginated appointments scoped strictly to the given patient_id."""
        stmt = (
            select(Appointment)
            .where(Appointment.patient_id == patient_id)
            .order_by(Appointment.created_at.desc(), Appointment.id.desc())
            .offset(max(0, offset))
            .limit(max(1, min(limit, 200)))
        )
        return list(self.db.execute(stmt).scalars().all())

    def book_first_available_slot(
        self,
        patient_id: str,
        doctor: DoctorCandidate,
        doctor_type: str,
        selected_slot: Optional[str] = None,
        appointment_date: Optional[str] = None,
        patient_name: Optional[str] = None,
        patient_mobile: Optional[str] = None,
        department: str = "General Medicine",
        branch: str = "Main Campus",
        consultation_type: str = "In-Person",
        consultation_fee: int = 500,
        idempotency_key: Optional[str] = None,
        booking_source: str = "PATIENT_WEB",
        allow_dynamic_slot: bool = False,
    ) -> AppointmentStatus:
        """Book the requested slot (or first unbooked slot) with idempotency & atomic lock."""
        date_str = (appointment_date or "").strip()

        if selected_slot and selected_slot.strip():
            requested = selected_slot.strip()
            if not allow_dynamic_slot and doctor.available_slots and requested not in doctor.available_slots:
                return AppointmentStatus(
                    booked=False,
                    doctor_id=doctor.doctor_id,
                    slot=requested,
                    message=f"Requested slot {requested} is not valid for {doctor.name}.",
                )
            return self.book_specific_slot(
                patient_id=patient_id,
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                doctor_type=doctor_type,
                slot=requested,
                appointment_date=date_str,
                patient_name=patient_name,
                patient_mobile=patient_mobile,
                department=department,
                branch=branch,
                consultation_type=consultation_type,
                consultation_fee=consultation_fee,
                idempotency_key=idempotency_key,
                booking_source=booking_source,
            )

        if not doctor.available_slots:
            return AppointmentStatus(
                booked=False,
                doctor_id=doctor.doctor_id,
                slot=None,
                message="No slots are configured for this doctor.",
            )

        unbooked = self.get_unbooked_slots(doctor, appointment_date=date_str or None)
        if not unbooked:
            return AppointmentStatus(
                booked=False,
                doctor_id=doctor.doctor_id,
                slot=None,
                message="All slots for this doctor are already booked.",
            )

        return self.book_specific_slot(
            patient_id=patient_id,
            doctor_id=doctor.doctor_id,
            doctor_name=doctor.name,
            doctor_type=doctor_type,
            slot=unbooked[0],
            appointment_date=date_str,
            patient_name=patient_name,
            patient_mobile=patient_mobile,
            department=department,
            branch=branch,
            consultation_type=consultation_type,
            consultation_fee=consultation_fee,
            idempotency_key=idempotency_key,
            booking_source=booking_source,
        )

    def book_specific_slot(
        self,
        patient_id: str,
        doctor_id: str,
        doctor_name: str,
        doctor_type: str,
        slot: str,
        appointment_date: str = "",
        patient_name: Optional[str] = None,
        patient_mobile: Optional[str] = None,
        department: str = "General Medicine",
        branch: str = "Main Campus",
        consultation_type: str = "In-Person",
        consultation_fee: int = 500,
        idempotency_key: Optional[str] = None,
        booking_source: str = "PATIENT_WEB",
    ) -> AppointmentStatus:
        """Attempt to book a specific doctor+date+slot; DB unique constraint prevents double booking."""
        if idempotency_key:
            existing = self.db.execute(
                select(Appointment).where(Appointment.idempotency_key == idempotency_key)
            ).scalars().first()
            if existing is not None:
                return AppointmentStatus(
                    booked=True,
                    appointment_id=existing.id,
                    booking_ref=existing.booking_ref,
                    doctor_id=existing.doctor_id,
                    appointment_date=existing.appointment_date or None,
                    slot=existing.slot,
                    status=existing.status,
                    message=f"Appointment confirmed ({existing.booking_ref}) with {existing.doctor_name} at {existing.slot}.",
                )

        booking_ref = _generate_booking_ref()
        active_key = f"{doctor_id}|{appointment_date}|{slot}"
        appointment = Appointment(
            booking_ref=booking_ref,
            patient_id=patient_id,
            patient_name=patient_name,
            patient_mobile=patient_mobile,
            doctor_id=doctor_id,
            doctor_name=doctor_name,
            doctor_type=doctor_type,
            department=department,
            branch=branch,
            consultation_type=consultation_type,
            consultation_fee=consultation_fee,
            appointment_date=appointment_date,
            slot=slot,
            active_slot_key=active_key,
            status="CONFIRMED",
            booking_source=booking_source,
            idempotency_key=idempotency_key,
        )
        try:
            self.db.add(appointment)
            self.db.flush()
            self.db.execute(
                delete(SlotHold).where(
                    SlotHold.doctor_id == doctor_id,
                    SlotHold.appointment_date == appointment_date,
                    SlotHold.slot == slot,
                )
            )
            self.db.commit()
            self.db.refresh(appointment)
            NotificationService(self.db).dispatch(
                patient_id=patient_id,
                appointment_id=appointment.id,
                event_type="APPOINTMENT_CONFIRMED",
                title="Appointment Confirmed",
                message=f"Ref {booking_ref}: {doctor_name} ({department}) on {appointment_date or 'Today'} at {slot}.",
                channels=("IN_APP",),
            )
            return AppointmentStatus(
                booked=True,
                appointment_id=appointment.id,
                booking_ref=booking_ref,
                doctor_id=doctor_id,
                appointment_date=appointment_date or None,
                slot=slot,
                status="CONFIRMED",
                message=f"Appointment confirmed ({booking_ref}) with {doctor_name} at {slot}.",
            )
        except IntegrityError:
            self.db.rollback()
            return AppointmentStatus(
                booked=False,
                doctor_id=doctor_id,
                appointment_date=appointment_date or None,
                slot=slot,
                message=f"Slot {slot} for {doctor_name} is already booked.",
            )

    def get_patient_appointment(
        self, patient_id: str, appointment_id: int
    ) -> Optional[Appointment]:
        """Return an appointment only if it belongs to patient_id."""
        return self.db.execute(
            select(Appointment).where(
                Appointment.id == appointment_id,
                Appointment.patient_id == patient_id,
            )
        ).scalars().first()

    def cancel_appointment(
        self, patient_id: str, appointment_id: int, reason: Optional[str] = None
    ) -> Optional[Appointment]:
        """Cancel and free a patient's booked slot atomically while keeping audit history."""
        row = self.get_patient_appointment(patient_id, appointment_id)
        if row is None or row.status == "CANCELLED":
            return None
        row.status = "CANCELLED"
        row.active_slot_key = None
        if reason:
            row.notes = reason.strip()
        self.db.commit()
        self.db.refresh(row)
        NotificationService(self.db).dispatch(
            patient_id=patient_id,
            appointment_id=row.id,
            event_type="APPOINTMENT_CANCELLED",
            title="Appointment Cancelled",
            message=f"Cancelled appointment {row.booking_ref or row.id} with {row.doctor_name} ({row.slot}).",
            channels=("IN_APP",),
        )
        return row

    def reschedule_appointment(
        self,
        patient_id: str,
        appointment_id: int,
        doctor: DoctorCandidate,
        new_slot: str,
        new_date: Optional[str] = None,
        allow_dynamic_slot: bool = False,
    ) -> AppointmentStatus:
        """Atomically move an existing appointment to new_slot/new_date; preserves old slot on conflict."""
        row = self.get_patient_appointment(patient_id, appointment_id)
        if row is None or row.status == "CANCELLED":
            return AppointmentStatus(
                booked=False,
                doctor_id=doctor.doctor_id,
                slot=None,
                message="Appointment not found for this patient session.",
            )
        requested = new_slot.strip()
        target_date = (new_date if new_date is not None else row.appointment_date).strip()
        if not allow_dynamic_slot and doctor.available_slots and requested not in doctor.available_slots:
            return AppointmentStatus(
                booked=False,
                doctor_id=doctor.doctor_id,
                slot=requested,
                message=f"Requested slot {requested} is not valid for {doctor.name}.",
            )
        if row.slot == requested and row.appointment_date == target_date:
            return AppointmentStatus(
                booked=True,
                appointment_id=row.id,
                booking_ref=row.booking_ref,
                doctor_id=doctor.doctor_id,
                appointment_date=target_date or None,
                slot=requested,
                status=row.status,
                message=f"Appointment is already scheduled with {doctor.name} at {requested}.",
            )
        row.appointment_date = target_date
        row.slot = requested
        row.active_slot_key = f"{doctor.doctor_id}|{target_date}|{requested}"
        row.status = "RESCHEDULED"
        try:
            self.db.commit()
            self.db.refresh(row)
            NotificationService(self.db).dispatch(
                patient_id=patient_id,
                appointment_id=row.id,
                event_type="APPOINTMENT_RESCHEDULED",
                title="Appointment Rescheduled",
                message=f"Rescheduled {row.booking_ref or row.id} with {doctor.name} to {target_date or 'Today'} at {requested}.",
                channels=("IN_APP",),
            )
            return AppointmentStatus(
                booked=True,
                appointment_id=row.id,
                booking_ref=row.booking_ref,
                doctor_id=doctor.doctor_id,
                appointment_date=target_date or None,
                slot=requested,
                status="RESCHEDULED",
                message=f"Appointment rescheduled with {doctor.name} to {requested}.",
            )
        except IntegrityError:
            self.db.rollback()
            return AppointmentStatus(
                booked=False,
                doctor_id=doctor.doctor_id,
                appointment_date=target_date or None,
                slot=requested,
                message=f"Slot {requested} for {doctor.name} is already booked.",
            )
