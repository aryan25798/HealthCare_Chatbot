"""Strict one-source-only doctor dispatcher."""

from dataclasses import dataclass
from typing import Optional

from app.schemas.triage import (
    DoctorCandidate,
    DoctorInfo,
    LogStatusType,
    ResponseType,
    RouterDecision,
    SourceUsedType,
)
from app.sources.db_specialist_source import DbSpecialistSource
from app.sources.excel_gp_source import ExcelGpSource


SPECIALTY_PRECHECKS: dict[str, str] = {
    "cardiology": "Carry previous ECG and cardiac reports, if available.",
    "dermatology": "Carry photographs of affected skin, if available.",
    "orthopedics": "Carry previous X-rays and scans, if available.",
    "neurology": "Carry previous neurological reports, if available.",
    "ENT": "Carry previous hearing or ENT reports, if available.",
    "gastroenterology": "Carry relevant investigation reports, if available.",
    "pediatrics": "Carry previous medical records and vaccination details, if relevant.",
}

EMERGENCY_PROCEDURE: list[str] = [
    "Call 112 immediately for emergency assistance.",
    "Call ambulance 108 where appropriate.",
    "Do not travel alone.",
    "Seek immediate emergency medical attention at the nearest emergency department.",
]

REFER_PROCEDURE: list[str] = [
    "Visit the nearest hospital OPD.",
    "Contact the appropriate healthcare helpline if necessary.",
]

NON_MEDICAL_PROCEDURE: list[str] = [
    "I am a healthcare assistant and can only help with medical symptoms and doctor recommendations.",
    "Please describe your health symptoms (for example: fever, headache, stomach pain, or skin rash).",
]


@dataclass
class DispatchResult:
    """Outcome of strict one-source-only dispatching."""

    response_type: ResponseType
    source_used: SourceUsedType
    status: LogStatusType
    doctor: Optional[DoctorCandidate]
    procedure: list[str]

    def to_doctor_info(self, unbooked_slots: Optional[list[str]] = None) -> Optional[DoctorInfo]:
        if self.doctor is None:
            return None
        return DoctorInfo(
            name=self.doctor.name,
            qualification_or_specialty=self.doctor.qualification_or_specialty,
            description=self.doctor.description,
            available_slots=(
                unbooked_slots if unbooked_slots is not None else list(self.doctor.available_slots)
            ),
        )


class Dispatcher:
    """Plain Python dispatcher enforcing strict one-source-only doctor retrieval."""

    def __init__(
        self,
        gp_source: ExcelGpSource,
        specialist_source: DbSpecialistSource,
        emergency_number: str = "112",
        ambulance_number: str = "108",
    ) -> None:
        self.gp_source = gp_source
        self.specialist_source = specialist_source
        self.emergency_number = emergency_number
        self.ambulance_number = ambulance_number

    def dispatch(self, decision: RouterDecision) -> DispatchResult:
        """Route to at most one doctor source based on decision.route."""
        if not decision.is_medical:
            return DispatchResult(
                response_type="REFER",
                source_used="NONE",
                status="REFER",
                doctor=None,
                procedure=list(NON_MEDICAL_PROCEDURE),
            )

        if decision.route == "EMERGENCY":
            return DispatchResult(
                response_type="EMERGENCY",
                source_used="NONE",
                status="EMERGENCY",
                doctor=None,
                procedure=[
                    f"Call {self.emergency_number} immediately for emergency assistance.",
                    f"Call ambulance {self.ambulance_number} where appropriate.",
                    "Do not travel alone.",
                    "Seek immediate emergency medical attention at the nearest emergency department.",
                ],
            )

        if decision.route == "GENERAL":
            doctor = self.gp_source.get_available_gp()
            if doctor is None:
                return DispatchResult(
                    response_type="REFER",
                    source_used="EXCEL",
                    status="REFER",
                    doctor=None,
                    procedure=list(REFER_PROCEDURE),
                )
            return DispatchResult(
                response_type="PHYSICIAN",
                source_used="EXCEL",
                status="SUCCESS",
                doctor=doctor,
                procedure=[
                    f"Consult {doctor.name} ({doctor.qualification_or_specialty}).",
                    "Confirm your appointment if you would like to reserve a slot.",
                    "Carry previous medical reports and current medicine list.",
                    "Return if symptoms worsen.",
                ],
            )

        if decision.route == "SPECIALIST":
            doctor = self.specialist_source.get_specialist_by_specialty(
                decision.specialty or ""
            )
            if doctor is None:
                return DispatchResult(
                    response_type="REFER",
                    source_used="DB",
                    status="REFER",
                    doctor=None,
                    procedure=list(REFER_PROCEDURE),
                )

            precheck = SPECIALTY_PRECHECKS.get(
                doctor.qualification_or_specialty,
                "Carry relevant previous investigation reports, if available.",
            )
            return DispatchResult(
                response_type="SPECIALIST",
                source_used="DB",
                status="SUCCESS",
                doctor=doctor,
                procedure=[
                    f"Consult {doctor.name} ({doctor.qualification_or_specialty} specialist).",
                    "Confirm your appointment if you would like to reserve a slot.",
                    "Carry previous medical reports and current medicine list.",
                    precheck,
                ],
            )

        raise ValueError(f"Unsupported route: {decision.route}")
