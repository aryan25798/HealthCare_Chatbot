"""Hospital directory and appointment booking adapter using DB + synchronized GP Excel."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import json
import re
from typing import Any, Optional
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.doctor import GeneralPhysician
from app.models.specialist import Specialist
from app.schemas.triage import AppointmentStatus, DoctorCandidate
from app.services.appointment_service import AppointmentService
from app.services.gp_sync_service import seed_general_physicians_from_excel
from app.services.scheduling_service import generate_slots_for_date


class HospitalBookingAdapter(ABC):
    """Abstract adapter for hospital directory and appointment scheduling."""

    @abstractmethod
    def find_general_physician(self) -> Optional[DoctorCandidate]:
        """Return an available General Physician."""

    @abstractmethod
    def find_general_physicians(
        self,
        *,
        limit: int = 5,
        exclude_ids: Optional[list[str]] = None,
        branch: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Return multiple eligible General Physicians with schedule metadata."""

    @abstractmethod
    def find_specialist(self, specialty: str) -> Optional[DoctorCandidate]:
        """Return an available Specialist for the requested specialty."""

    @abstractmethod
    def find_specialists(
        self,
        specialty: str,
        *,
        limit: int = 5,
        exclude_ids: Optional[list[str]] = None,
        branch: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Return multiple eligible Specialists with schedule metadata."""

    @abstractmethod
    def find_doctor_by_id(
        self, doctor_id: str, doctor_type: str
    ) -> Optional[DoctorCandidate]:
        """Look up a specific active doctor by ID and type (GENERAL or SPECIALIST)."""

    @abstractmethod
    def get_unbooked_slots(
        self,
        doctor: DoctorCandidate,
        target_date: Optional[str] = None,
        patient_id: Optional[str] = None,
    ) -> list[str]:
        """Return authoritative unbooked slots for the given doctor (optionally on target_date)."""

    @abstractmethod
    def book_slot(
        self,
        *,
        patient_id: str,
        doctor: DoctorCandidate,
        doctor_type: str,
        selected_slot: Optional[str] = None,
        appointment_date: Optional[str] = None,
        patient_name: Optional[str] = None,
        patient_mobile: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        booking_source: str = "PATIENT_WEB",
    ) -> AppointmentStatus:
        """Create a confirmed appointment transactionally."""


def _gp_to_dict(gp: GeneralPhysician, slots: list[str]) -> dict[str, Any]:
    return {
        "doctor_id": gp.doctor_id,
        "name": gp.name,
        "qualification_or_specialty": gp.qualification,
        "department": gp.department,
        "experience_years": gp.experience_years,
        "branch": gp.branch,
        "consultation_fee": gp.consultation_fee,
        "consultation_type": gp.consultation_type,
        "consultation_duration_mins": gp.consultation_duration_mins,
        "photo_url": gp.photo_url,
        "description": gp.description,
        "doctor_type": "GENERAL",
        "available_slots": slots,
    }


def _spec_to_dict(spec: Specialist, slots: list[str]) -> dict[str, Any]:
    return {
        "doctor_id": f"SP{spec.id:03d}",
        "name": spec.name,
        "qualification_or_specialty": spec.specialty,
        "qualification": spec.qualification,
        "department": spec.department,
        "experience_years": spec.experience_years,
        "branch": spec.branch,
        "consultation_fee": spec.consultation_fee,
        "consultation_type": spec.consultation_type,
        "consultation_duration_mins": spec.consultation_duration_mins,
        "photo_url": spec.photo_url,
        "description": spec.description,
        "doctor_type": "SPECIALIST",
        "available_slots": slots,
    }


class LocalHospitalAdapter(HospitalBookingAdapter):
    """Hospital adapter backed by DB GeneralPhysicians (+ Excel sync), Specialists, and Scheduling."""

    def __init__(self, db: Session, gp_excel_path: str) -> None:
        self.db = db
        self.gp_excel_path = gp_excel_path
        self.appointment_service = AppointmentService(db)

    def _gp_row_to_candidate(self, gp: GeneralPhysician) -> DoctorCandidate:
        slots = [s.strip() for s in str(gp.slot_times or "").split(",") if s.strip()]
        return DoctorCandidate(
            doctor_id=gp.doctor_id,
            name=gp.name,
            qualification_or_specialty=gp.qualification,
            description=gp.description,
            available_slots=slots,
            source="EXCEL",
        )

    def _spec_row_to_candidate(self, spec: Specialist) -> DoctorCandidate:
        try:
            slots = json.loads(spec.available_slots)
        except (json.JSONDecodeError, TypeError):
            slots = [s.strip() for s in str(spec.available_slots).split(",") if s.strip()]
        return DoctorCandidate(
            doctor_id=f"SP{spec.id:03d}",
            name=spec.name,
            qualification_or_specialty=spec.specialty,
            description=spec.description,
            available_slots=[str(s).strip() for s in slots if str(s).strip()],
            source="DB",
        )

    def find_general_physician(self) -> Optional[DoctorCandidate]:
        gp = self.db.execute(
            select(GeneralPhysician)
            .where(GeneralPhysician.active.is_(True))
            .order_by(GeneralPhysician.doctor_id.asc())
            .limit(1)
        ).scalars().first()
        if gp is None:
            return None
        return self._gp_row_to_candidate(gp)

    def find_general_physicians(
        self,
        *,
        limit: int = 5,
        exclude_ids: Optional[list[str]] = None,
        branch: Optional[str] = None,
        target_date: Optional[str] = None,
        patient_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        stmt = select(GeneralPhysician).where(GeneralPhysician.active.is_(True))
        if exclude_ids:
            stmt = stmt.where(GeneralPhysician.doctor_id.notin_(exclude_ids))
        if branch and branch.strip():
            stmt = stmt.where(func.lower(GeneralPhysician.branch) == branch.strip().lower())
        stmt = stmt.order_by(GeneralPhysician.doctor_id.asc()).limit(max(1, min(limit, 10)))
        rows = list(self.db.execute(stmt).scalars().all())
        if not rows and not exclude_ids and not branch:
            seed_general_physicians_from_excel(self.db, self.gp_excel_path)
            rows = list(self.db.execute(stmt).scalars().all())
        results: list[dict[str, Any]] = []
        date_str = target_date or datetime.now(timezone.utc).date().isoformat()
        for gp in rows:
            sched = generate_slots_for_date(
                self.db,
                doctor_id=gp.doctor_id,
                target_date_str=date_str,
                branch=gp.branch,
                working_days_json=gp.working_days,
                working_hours_json=gp.working_hours,
                break_timings_json=gp.break_timings,
                duration_mins=gp.consultation_duration_mins,
                buffer_mins=gp.buffer_mins,
                patient_id=patient_id,
            )
            results.append(_gp_to_dict(gp, sched["slots"]))
        return results

    def find_specialist(self, specialty: str) -> Optional[DoctorCandidate]:
        row = self.db.execute(
            select(Specialist)
            .where(
                Specialist.active.is_(True),
                func.lower(Specialist.specialty) == specialty.strip().lower(),
            )
            .order_by(Specialist.id.asc())
            .limit(1)
        ).scalars().first()
        if row is None:
            return None
        return self._spec_row_to_candidate(row)

    def find_specialists(
        self,
        specialty: str,
        *,
        limit: int = 5,
        exclude_ids: Optional[list[str]] = None,
        branch: Optional[str] = None,
        target_date: Optional[str] = None,
        patient_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        stmt = select(Specialist).where(
            Specialist.active.is_(True),
            func.lower(Specialist.specialty) == specialty.strip().lower(),
        )
        if exclude_ids:
            excl_pks: list[int] = []
            for doc_id in exclude_ids:
                m = re.fullmatch(r"SP(\d+)", (doc_id or "").strip())
                if m:
                    excl_pks.append(int(m.group(1)))
            if excl_pks:
                stmt = stmt.where(Specialist.id.notin_(excl_pks))
        if branch and branch.strip():
            stmt = stmt.where(func.lower(Specialist.branch) == branch.strip().lower())
        stmt = stmt.order_by(Specialist.id.asc()).limit(max(1, min(limit, 10)))
        rows = list(self.db.execute(stmt).scalars().all())
        results: list[dict[str, Any]] = []
        date_str = target_date or datetime.now(timezone.utc).date().isoformat()
        for spec in rows:
            doc_id = f"SP{spec.id:03d}"
            sched = generate_slots_for_date(
                self.db,
                doctor_id=doc_id,
                target_date_str=date_str,
                branch=spec.branch,
                working_days_json=spec.working_days,
                working_hours_json=spec.working_hours,
                break_timings_json=spec.break_timings,
                duration_mins=spec.consultation_duration_mins,
                buffer_mins=spec.buffer_mins,
                patient_id=patient_id,
            )
            results.append(_spec_to_dict(spec, sched["slots"]))
        return results

    def find_doctor_by_id(
        self, doctor_id: str, doctor_type: str
    ) -> Optional[DoctorCandidate]:
        if doctor_type == "GENERAL":
            gp = self.db.execute(
                select(GeneralPhysician).where(
                    GeneralPhysician.doctor_id == doctor_id,
                    GeneralPhysician.active.is_(True),
                )
            ).scalars().first()
            if gp is not None:
                return self._gp_row_to_candidate(gp)
            return None

        match = re.fullmatch(r"SP(\d+)", (doctor_id or "").strip())
        if not match:
            return None
        spec_pk = int(match.group(1))
        row = self.db.execute(
            select(Specialist).where(Specialist.id == spec_pk, Specialist.active.is_(True))
        ).scalars().first()
        if row is None:
            return None
        return self._spec_row_to_candidate(row)

    def get_doctor_schedule_info(self, doctor_id: str, doctor_type: str) -> Optional[dict[str, Any]]:
        if doctor_type == "GENERAL":
            gp = self.db.execute(
                select(GeneralPhysician).where(
                    GeneralPhysician.doctor_id == doctor_id,
                    GeneralPhysician.active.is_(True),
                )
            ).scalars().first()
            if gp is None:
                return None
            return {
                "doctor_id": gp.doctor_id,
                "name": gp.name,
                "department": gp.department,
                "branch": gp.branch,
                "consultation_fee": gp.consultation_fee,
                "consultation_type": gp.consultation_type,
                "working_days": gp.working_days,
                "working_hours": gp.working_hours,
                "break_timings": gp.break_timings,
                "duration_mins": gp.consultation_duration_mins,
                "buffer_mins": gp.buffer_mins,
            }
        match = re.fullmatch(r"SP(\d+)", (doctor_id or "").strip())
        if not match:
            return None
        row = self.db.execute(
            select(Specialist).where(Specialist.id == int(match.group(1)), Specialist.active.is_(True))
        ).scalars().first()
        if row is None:
            return None
        return {
            "doctor_id": f"SP{row.id:03d}",
            "name": row.name,
            "department": row.department,
            "branch": row.branch,
            "consultation_fee": row.consultation_fee,
            "consultation_type": row.consultation_type,
            "working_days": row.working_days,
            "working_hours": row.working_hours,
            "break_timings": row.break_timings,
            "duration_mins": row.consultation_duration_mins,
            "buffer_mins": row.buffer_mins,
        }

    def get_unbooked_slots(
        self,
        doctor: DoctorCandidate,
        target_date: Optional[str] = None,
        patient_id: Optional[str] = None,
    ) -> list[str]:
        if target_date:
            doc_type = "GENERAL" if doctor.source == "EXCEL" else "SPECIALIST"
            info = self.get_doctor_schedule_info(doctor.doctor_id, doc_type)
            if info is not None:
                sched = generate_slots_for_date(
                    self.db,
                    doctor_id=doctor.doctor_id,
                    target_date_str=target_date,
                    branch=info["branch"],
                    working_days_json=info["working_days"],
                    working_hours_json=info["working_hours"],
                    break_timings_json=info["break_timings"],
                    duration_mins=info["duration_mins"],
                    buffer_mins=info["buffer_mins"],
                    patient_id=patient_id,
                )
                return sched["slots"]
        return self.appointment_service.get_unbooked_slots(doctor, appointment_date=target_date)

    def book_slot(
        self,
        *,
        patient_id: str,
        doctor: DoctorCandidate,
        doctor_type: str,
        selected_slot: Optional[str] = None,
        appointment_date: Optional[str] = None,
        patient_name: Optional[str] = None,
        patient_mobile: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        booking_source: str = "PATIENT_WEB",
    ) -> AppointmentStatus:
        info = self.get_doctor_schedule_info(doctor.doctor_id, doctor_type) or {}
        return self.appointment_service.book_first_available_slot(
            patient_id=patient_id,
            doctor=doctor,
            doctor_type=doctor_type,
            selected_slot=selected_slot,
            appointment_date=appointment_date,
            patient_name=patient_name,
            patient_mobile=patient_mobile,
            department=info.get("department", "General Medicine" if doctor_type == "GENERAL" else doctor.qualification_or_specialty),
            branch=info.get("branch", "Main Campus"),
            consultation_type=info.get("consultation_type", "In-Person"),
            consultation_fee=info.get("consultation_fee", 500),
            idempotency_key=idempotency_key,
            booking_source=booking_source,
            allow_dynamic_slot=bool(appointment_date),
        )


def get_hospital_adapter(db: Session, settings: Settings) -> HospitalBookingAdapter:
    """Return the local hospital adapter backed by DB + synchronized Excel."""
    return LocalHospitalAdapter(db=db, gp_excel_path=settings.gp_excel_path)
