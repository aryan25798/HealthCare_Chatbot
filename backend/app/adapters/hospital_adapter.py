"""Hospital directory and appointment booking adapter using local Excel and SQLite/PostgreSQL."""

from abc import ABC, abstractmethod
import json
from pathlib import Path
import re
from typing import Optional
import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.specialist import Specialist
from app.schemas.triage import AppointmentStatus, DoctorCandidate
from app.services.appointment_service import AppointmentService
from app.sources.db_specialist_source import DbSpecialistSource
from app.sources.excel_gp_source import EXCEL_HEADERS, ExcelGpSource, ensure_sample_gp_excel


class HospitalBookingAdapter(ABC):
    """Abstract adapter for hospital directory and appointment scheduling."""

    @abstractmethod
    def find_general_physician(self) -> Optional[DoctorCandidate]:
        """Return an available General Physician from the GP directory."""

    @abstractmethod
    def find_specialist(self, specialty: str) -> Optional[DoctorCandidate]:
        """Return an available Specialist for the requested specialty."""

    @abstractmethod
    def find_doctor_by_id(
        self, doctor_id: str, doctor_type: str
    ) -> Optional[DoctorCandidate]:
        """Look up a specific active doctor by ID and type (GENERAL or SPECIALIST)."""

    @abstractmethod
    def get_unbooked_slots(self, doctor: DoctorCandidate) -> list[str]:
        """Return authoritative unbooked slots for the given doctor."""

    @abstractmethod
    def book_slot(
        self,
        *,
        patient_id: str,
        doctor: DoctorCandidate,
        doctor_type: str,
        selected_slot: Optional[str] = None,
    ) -> AppointmentStatus:
        """Create a confirmed appointment transactionally."""


class LocalHospitalAdapter(HospitalBookingAdapter):
    """Hospital adapter backed by ExcelGpSource, SQLite/PostgreSQL, and AppointmentService."""

    def __init__(self, db: Session, gp_excel_path: str) -> None:
        self.db = db
        self.gp_excel_path = gp_excel_path
        self.gp_source = ExcelGpSource(gp_excel_path)
        self.specialist_source = DbSpecialistSource(db)
        self.appointment_service = AppointmentService(db)

    def find_general_physician(self) -> Optional[DoctorCandidate]:
        return self.gp_source.get_available_gp()

    def find_specialist(self, specialty: str) -> Optional[DoctorCandidate]:
        return self.specialist_source.get_specialist_by_specialty(specialty)

    def find_doctor_by_id(
        self, doctor_id: str, doctor_type: str
    ) -> Optional[DoctorCandidate]:
        if doctor_type == "GENERAL":
            excel_path = ensure_sample_gp_excel(Path(self.gp_excel_path))
            wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
            try:
                rows = list(wb.active.iter_rows(values_only=True))
                if not rows:
                    return None
                headers = [str(c).strip() if c is not None else "" for c in rows[0]]
                idx = {n: i for i, n in enumerate(headers)}
                if not set(EXCEL_HEADERS).issubset(idx.keys()):
                    return None
                for row in rows[1:]:
                    if not row or all(c is None for c in row):
                        continue
                    if str(row[idx["doctor_id"]]).strip() != doctor_id:
                        continue
                    active_val = row[idx["active"]]
                    is_active = active_val is True or str(active_val).strip().lower() in {"true", "1", "yes"}
                    if not is_active:
                        return None
                    slots = [s.strip() for s in str(row[idx["slot_times"]] or "").split(",") if s.strip()]
                    return DoctorCandidate(
                        doctor_id=doctor_id,
                        name=str(row[idx["name"]] or "").strip(),
                        qualification_or_specialty=str(row[idx["qualification"]] or "").strip(),
                        description=str(row[idx["description"]] or "").strip(),
                        available_slots=slots,
                        source="EXCEL",
                    )
                return None
            finally:
                wb.close()

        match = re.fullmatch(r"SP(\d+)", (doctor_id or "").strip())
        if not match:
            return None
        spec_pk = int(match.group(1))
        row = self.db.execute(
            select(Specialist).where(Specialist.id == spec_pk, Specialist.active.is_(True))
        ).scalars().first()
        if row is None:
            return None
        try:
            slots = json.loads(row.available_slots)
        except (json.JSONDecodeError, TypeError):
            slots = [s.strip() for s in str(row.available_slots).split(",") if s.strip()]
        return DoctorCandidate(
            doctor_id=f"SP{row.id:03d}",
            name=row.name,
            qualification_or_specialty=row.specialty,
            description=row.description,
            available_slots=[str(s).strip() for s in slots if str(s).strip()],
            source="DB",
        )

    def get_unbooked_slots(self, doctor: DoctorCandidate) -> list[str]:
        return self.appointment_service.get_unbooked_slots(doctor)

    def book_slot(
        self,
        *,
        patient_id: str,
        doctor: DoctorCandidate,
        doctor_type: str,
        selected_slot: Optional[str] = None,
    ) -> AppointmentStatus:
        return self.appointment_service.book_first_available_slot(
            patient_id=patient_id,
            doctor=doctor,
            doctor_type=doctor_type,
            selected_slot=selected_slot,
        )


def get_hospital_adapter(db: Session, settings: Settings) -> HospitalBookingAdapter:
    """Return the local hospital adapter backed by Excel and SQLite/PostgreSQL."""
    return LocalHospitalAdapter(db=db, gp_excel_path=settings.gp_excel_path)
