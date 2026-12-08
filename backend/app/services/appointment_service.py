"""Transactional appointment booking service with double-booking protection."""

from typing import Optional
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.schemas.triage import AppointmentStatus, DoctorCandidate


class AppointmentService:
    """Manages appointment booking only after explicit patient confirmation."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_unbooked_slots(self, doctor: DoctorCandidate) -> list[str]:
        """Return actual unbooked slots for the given doctor."""
        if not doctor.available_slots:
            return []
        booked_slots_stmt = select(Appointment.slot).where(
            Appointment.doctor_id == doctor.doctor_id
        )
        booked_slots = set(self.db.execute(booked_slots_stmt).scalars().all())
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
    ) -> AppointmentStatus:
        """Book the requested slot (if provided) or the first unbooked slot."""
        if not doctor.available_slots:
            return AppointmentStatus(
                booked=False,
                doctor_id=doctor.doctor_id,
                slot=None,
                message="No slots are configured for this doctor.",
            )

        if selected_slot and selected_slot.strip():
            requested = selected_slot.strip()
            if requested not in doctor.available_slots:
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
            )

        unbooked = self.get_unbooked_slots(doctor)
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
        )

    def book_specific_slot(
        self,
        patient_id: str,
        doctor_id: str,
        doctor_name: str,
        doctor_type: str,
        slot: str,
    ) -> AppointmentStatus:
        """Attempt to book a specific doctor_id + slot; database constraint prevents double booking."""
        appointment = Appointment(
            patient_id=patient_id,
            doctor_id=doctor_id,
            doctor_name=doctor_name,
            doctor_type=doctor_type,
            slot=slot,
        )
        try:
            self.db.add(appointment)
            self.db.commit()
            return AppointmentStatus(
                booked=True,
                doctor_id=doctor_id,
                slot=slot,
                message=f"Appointment confirmed with {doctor_name} at {slot}.",
            )
        except IntegrityError:
            self.db.rollback()
            return AppointmentStatus(
                booked=False,
                doctor_id=doctor_id,
                slot=slot,
                message=f"Slot {slot} for {doctor_name} is already booked.",
            )
