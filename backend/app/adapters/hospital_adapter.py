"""Hospital HIS/EHR integration adapter interfaces and local implementation."""

from abc import ABC, abstractmethod
from typing import Optional
from sqlalchemy.orm import Session

from app.schemas.triage import AppointmentStatus, DoctorCandidate
from app.services.appointment_service import AppointmentService
from app.sources.db_specialist_source import DbSpecialistSource
from app.sources.excel_gp_source import ExcelGpSource


class HospitalBookingAdapter(ABC):
    """Abstract adapter for hospital directory and appointment scheduling systems."""

    @abstractmethod
    def find_general_physician(self) -> Optional[DoctorCandidate]:
        """Return an available General Physician from the GP directory."""

    @abstractmethod
    def find_specialist(self, specialty: str) -> Optional[DoctorCandidate]:
        """Return an available Specialist for the requested specialty."""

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
    """Default local adapter backed by ExcelGpSource, SQLite/PostgreSQL, and AppointmentService."""

    def __init__(self, db: Session, gp_excel_path: str) -> None:
        self.db = db
        self.gp_source = ExcelGpSource(gp_excel_path)
        self.specialist_source = DbSpecialistSource(db)
        self.appointment_service = AppointmentService(db)

    def find_general_physician(self) -> Optional[DoctorCandidate]:
        return self.gp_source.get_available_gp()

    def find_specialist(self, specialty: str) -> Optional[DoctorCandidate]:
        return self.specialist_source.get_specialist_by_specialty(specialty)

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
