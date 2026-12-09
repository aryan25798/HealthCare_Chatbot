"""Policy-controlled Tool & MCP Gateway enforcing least-privilege hospital access."""

from datetime import datetime, timezone
import re
from typing import Any, Optional
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.adapters.hospital_adapter import HospitalBookingAdapter, get_hospital_adapter
from app.config import Settings
from app.schemas.triage import DoctorCandidate, KnowledgeCategory, SpecialtyType
from app.services.appointment_service import AppointmentService
from app.services.knowledge_service import HospitalKnowledgeService
from app.services.logging_service import LoggingService
from app.services.patient_service import PatientService
from app.services.scheduling_service import hold_slot


class SearchKnowledgeArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=200)
    category: Optional[KnowledgeCategory] = None


class SearchGpArgs(BaseModel):
    exclude_doctor_ids: list[str] = Field(default_factory=list)
    preferred_date: Optional[str] = Field(default=None, max_length=16)
    branch: Optional[str] = Field(default=None, max_length=80)


class SearchSpecialistsArgs(BaseModel):
    specialty: SpecialtyType
    exclude_doctor_ids: list[str] = Field(default_factory=list)
    preferred_date: Optional[str] = Field(default=None, max_length=16)
    branch: Optional[str] = Field(default=None, max_length=80)


class CheckAvailabilityArgs(BaseModel):
    doctor_id: str = Field(..., min_length=1, max_length=64)
    doctor_type: str = Field(..., pattern="^(GENERAL|SPECIALIST)$")
    appointment_date: Optional[str] = Field(default=None, max_length=16)


class SavePatientIntakeArgs(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    age: Optional[int] = Field(default=None, ge=0, le=120)
    date_of_birth: Optional[str] = Field(default=None, max_length=16)
    mobile: str = Field(..., min_length=10, max_length=24)
    email: Optional[str] = Field(default=None, max_length=120)
    gender: Optional[str] = Field(default=None, max_length=16)
    is_existing_patient: bool = False
    existing_mrn: Optional[str] = Field(default=None, max_length=64)
    guardian_name: Optional[str] = Field(default=None, max_length=120)
    guardian_relation: Optional[str] = Field(default=None, max_length=48)
    preferred_date: Optional[str] = Field(default=None, max_length=16)
    preferred_time: Optional[str] = Field(default=None, max_length=32)


class ProposeBookingArgs(BaseModel):
    doctor_id: str = Field(..., min_length=1, max_length=64)
    doctor_name: str = Field(..., min_length=1, max_length=120)
    doctor_type: str = Field(..., pattern="^(GENERAL|SPECIALIST)$")
    slot: str = Field(..., min_length=1, max_length=64)
    appointment_date: Optional[str] = Field(default=None, max_length=16)


def _sanitize_untrusted_text(value: str) -> str:
    """Strip control/prompt-injection characters from retrieved directory text."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))
    return cleaned.strip()[:300]


TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "get_hospital_info",
        "description": "Retrieve CareRoute hospital departments, OPD hours, and emergency contact numbers.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "search_hospital_knowledge",
        "description": "Search clinician-verified hospital policies, diagnostic preparation (fasting/ultrasound), insurance/TPA desk, visiting hours, and check-in instructions.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "category": {
                    "type": "string",
                    "enum": ["departments", "diagnostics", "insurance", "visiting", "preparation", "general"],
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "search_general_physicians",
        "description": "Search multiple active General Physicians with real slots for a date (default today). Pass exclude_doctor_ids if the patient rejected a doctor.",
        "parameters": {
            "type": "object",
            "properties": {
                "exclude_doctor_ids": {"type": "array", "items": {"type": "string"}},
                "preferred_date": {"type": "string"},
                "branch": {"type": "string"},
            },
            "required": [],
        },
    },
    {
        "name": "search_specialists",
        "description": "Search multiple active Specialist doctors for a specialty with real slots for a date (default today). Pass exclude_doctor_ids if the patient rejected a doctor.",
        "parameters": {
            "type": "object",
            "properties": {
                "specialty": {
                    "type": "string",
                    "enum": [
                        "cardiology",
                        "dermatology",
                        "orthopedics",
                        "neurology",
                        "ENT",
                        "gastroenterology",
                        "pediatrics",
                    ],
                },
                "exclude_doctor_ids": {"type": "array", "items": {"type": "string"}},
                "preferred_date": {"type": "string"},
                "branch": {"type": "string"},
            },
            "required": ["specialty"],
        },
    },
    {
        "name": "check_appointment_availability",
        "description": "Check real unbooked appointment slots for a specific doctor_id, doctor_type, and optional appointment_date (YYYY-MM-DD within 30 days).",
        "parameters": {
            "type": "object",
            "properties": {
                "doctor_id": {"type": "string"},
                "doctor_type": {"type": "string", "enum": ["GENERAL", "SPECIALIST"]},
                "appointment_date": {"type": "string"},
            },
            "required": ["doctor_id", "doctor_type"],
        },
    },
    {
        "name": "check_patient_registration",
        "description": "Check if mandatory patient registration details (full name, age/DOB, mobile, guardian for minors) have already been collected in this session.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "save_patient_intake",
        "description": "Save and validate mandatory patient details before booking an appointment.",
        "parameters": {
            "type": "object",
            "properties": {
                "full_name": {"type": "string"},
                "age": {"type": "integer"},
                "date_of_birth": {"type": "string"},
                "mobile": {"type": "string"},
                "email": {"type": "string"},
                "gender": {"type": "string"},
                "is_existing_patient": {"type": "boolean"},
                "existing_mrn": {"type": "string"},
                "guardian_name": {"type": "string"},
                "guardian_relation": {"type": "string"},
                "preferred_date": {"type": "string"},
                "preferred_time": {"type": "string"},
            },
            "required": ["full_name", "mobile"],
        },
    },
    {
        "name": "propose_appointment_booking",
        "description": "Hold and prepare an appointment confirmation proposal ONLY after mandatory patient registration is complete. Does NOT confirm until the patient clicks Confirm.",
        "parameters": {
            "type": "object",
            "properties": {
                "doctor_id": {"type": "string"},
                "doctor_name": {"type": "string"},
                "doctor_type": {"type": "string", "enum": ["GENERAL", "SPECIALIST"]},
                "slot": {"type": "string"},
                "appointment_date": {"type": "string"},
            },
            "required": ["doctor_id", "doctor_name", "doctor_type", "slot"],
        },
    },
]


class PolicyControlledToolGateway:
    """Validates, authorizes, and executes allowlisted hospital tools for the AI agent."""

    def __init__(
        self,
        db: Session,
        settings: Settings,
        patient_id: str,
        adapter: Optional[HospitalBookingAdapter] = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.patient_id = patient_id
        self.logger = LoggingService(db)
        self.appointment_service = AppointmentService(db)
        self.adapter = adapter or get_hospital_adapter(db, settings)
        self._doctor_source_used: Optional[str] = None
        self.last_doctor: Optional[dict[str, Any]] = None
        self.last_doctors: list[dict[str, Any]] = []
        self.last_slots: list[str] = []
        self.patient_profile_required: bool = False
        self.booking_proposal: Optional[dict[str, Any]] = None
        self.tools_invoked: list[str] = []

    def _find_gp_by_id(self, doctor_id: str) -> Optional[DoctorCandidate]:
        return self.adapter.find_doctor_by_id(doctor_id, "GENERAL")

    def _find_specialist_by_id(self, doctor_id: str) -> Optional[DoctorCandidate]:
        return self.adapter.find_doctor_by_id(doctor_id, "SPECIALIST")

    def execute(self, tool_name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
        """Execute an allowlisted tool with strict schema & policy checks."""
        if tool_name not in {t["name"] for t in TOOL_DECLARATIONS}:
            return {"error": f"Tool '{tool_name}' is not permitted."}

        self.tools_invoked.append(tool_name)

        try:
            if tool_name == "get_hospital_info":
                return {
                    "departments": [
                        "General Medicine (GP)",
                        "Cardiology",
                        "Dermatology",
                        "Orthopedics",
                        "Neurology",
                        "ENT",
                        "Gastroenterology",
                        "Pediatrics",
                    ],
                    "opd_hours": "Monday to Saturday, 08:30 AM – 06:00 PM",
                    "emergency_hours": "24/7 Emergency Department",
                    "emergency_number": self.settings.emergency_number,
                    "ambulance_number": self.settings.ambulance_number,
                }

            if tool_name == "search_hospital_knowledge":
                args = SearchKnowledgeArgs.model_validate(raw_args)
                matches = HospitalKnowledgeService(self.db).search(
                    query=args.query, category=args.category, top_k=3
                )
                sanitized = [
                    {
                        "title": _sanitize_untrusted_text(str(m["title"])),
                        "category": str(m["category"]),
                        "content": _sanitize_untrusted_text(str(m["content"])),
                        "verified_by": _sanitize_untrusted_text(str(m["verified_by"])),
                    }
                    for m in matches
                ]
                return {"found": bool(sanitized), "articles": sanitized}

            if tool_name == "search_general_physicians":
                if self._doctor_source_used == "DB":
                    return {"error": "Policy violation: cannot query GP Excel after querying Specialist DB in the same turn."}
                args = SearchGpArgs.model_validate(raw_args or {})
                self._doctor_source_used = "EXCEL"
                docs = self.adapter.find_general_physicians(
                    limit=5,
                    exclude_ids=args.exclude_doctor_ids,
                    branch=args.branch,
                    target_date=args.preferred_date,
                    patient_id=self.patient_id,
                )
                if not docs:
                    self.logger.record(
                        patient_id=self.patient_id,
                        route="GENERAL",
                        priority="NORMAL",
                        source_used="EXCEL",
                        status="REFER",
                        duration_ms=0,
                    )
                    return {"found": False, "doctors": [], "message": "No active GP available matching filters."}
                for d in docs:
                    d["name"] = _sanitize_untrusted_text(d["name"])
                    d["description"] = _sanitize_untrusted_text(d["description"])
                self.last_doctors = docs
                self.last_doctor = docs[0]
                self.last_slots = docs[0].get("available_slots", [])
                self.logger.record(
                    patient_id=self.patient_id,
                    route="GENERAL",
                    priority="NORMAL",
                    source_used="EXCEL",
                    doctor_id=docs[0]["doctor_id"],
                    status="SUCCESS",
                    duration_ms=0,
                )
                return {"found": True, "doctor": docs[0], "doctors": docs}

            if tool_name == "search_specialists":
                if self._doctor_source_used == "EXCEL":
                    return {"error": "Policy violation: cannot query Specialist DB after querying GP Excel in the same turn."}
                args = SearchSpecialistsArgs.model_validate(raw_args)
                self._doctor_source_used = "DB"
                docs = self.adapter.find_specialists(
                    args.specialty,
                    limit=5,
                    exclude_ids=args.exclude_doctor_ids,
                    branch=args.branch,
                    target_date=args.preferred_date,
                    patient_id=self.patient_id,
                )
                if not docs:
                    self.logger.record(
                        patient_id=self.patient_id,
                        route="SPECIALIST",
                        priority="NORMAL",
                        source_used="DB",
                        status="REFER",
                        duration_ms=0,
                    )
                    return {"found": False, "doctors": [], "message": f"No active {args.specialty} specialist available."}
                for d in docs:
                    d["name"] = _sanitize_untrusted_text(d["name"])
                    d["description"] = _sanitize_untrusted_text(d["description"])
                self.last_doctors = docs
                self.last_doctor = docs[0]
                self.last_slots = docs[0].get("available_slots", [])
                self.logger.record(
                    patient_id=self.patient_id,
                    route="SPECIALIST",
                    priority="NORMAL",
                    source_used="DB",
                    doctor_id=docs[0]["doctor_id"],
                    status="SUCCESS",
                    duration_ms=0,
                )
                return {"found": True, "doctor": docs[0], "doctors": docs}

            if tool_name == "check_appointment_availability":
                args = CheckAvailabilityArgs.model_validate(raw_args)
                candidate = (
                    self._find_gp_by_id(args.doctor_id)
                    if args.doctor_type == "GENERAL"
                    else self._find_specialist_by_id(args.doctor_id)
                )
                if candidate is None:
                    return {"found": False, "available_slots": [], "message": "Doctor not found."}
                date_str = args.appointment_date or datetime.now(timezone.utc).date().isoformat()
                slots = self.adapter.get_unbooked_slots(
                    candidate, target_date=date_str, patient_id=self.patient_id
                )
                self.last_slots = slots
                return {
                    "found": True,
                    "doctor_id": candidate.doctor_id,
                    "appointment_date": date_str,
                    "available_slots": slots,
                }

            if tool_name == "check_patient_registration":
                profile = PatientService(self.db).get_profile(self.patient_id)
                if profile is None:
                    self.patient_profile_required = True
                    return {
                        "registered": False,
                        "required_fields": ["full_name", "age_or_dob", "mobile", "guardian_name (if under 18)"],
                    }
                self.patient_profile_required = False
                return {
                    "registered": True,
                    "patient_id": profile.patient_id,
                    "full_name": profile.full_name,
                    "age": profile.age,
                    "mobile": profile.mobile,
                    "is_existing_patient": profile.is_existing_patient,
                }

            if tool_name == "save_patient_intake":
                args = SavePatientIntakeArgs.model_validate(raw_args)
                try:
                    profile = PatientService(self.db).upsert_profile(
                        self.patient_id,
                        **args.model_dump(),
                    )
                    self.patient_profile_required = False
                    return {
                        "saved": True,
                        "patient_id": profile.patient_id,
                        "full_name": profile.full_name,
                        "mobile": profile.mobile,
                    }
                except ValueError as exc:
                    self.patient_profile_required = True
                    return {"saved": False, "error": str(exc)}

            if tool_name == "propose_appointment_booking":
                args = ProposeBookingArgs.model_validate(raw_args)
                profile = PatientService(self.db).get_profile(self.patient_id)
                if profile is None:
                    self.patient_profile_required = True
                    return {
                        "proposed": False,
                        "patient_profile_required": True,
                        "message": "Patient details (full name, age/DOB, mobile) must be collected before scheduling an appointment.",
                    }
                candidate = (
                    self._find_gp_by_id(args.doctor_id)
                    if args.doctor_type == "GENERAL"
                    else self._find_specialist_by_id(args.doctor_id)
                )
                if candidate is None:
                    return {"proposed": False, "message": "Doctor not found."}
                date_str = args.appointment_date or datetime.now(timezone.utc).date().isoformat()
                slots = self.adapter.get_unbooked_slots(
                    candidate, target_date=date_str, patient_id=self.patient_id
                )
                if args.slot not in slots:
                    return {
                        "proposed": False,
                        "message": f"Slot {args.slot} on {date_str} is not available. Available slots: {', '.join(slots) or 'None'}.",
                    }
                hold_res = hold_slot(
                    self.db,
                    patient_id=self.patient_id,
                    doctor_id=candidate.doctor_id,
                    appointment_date=date_str,
                    slot=args.slot,
                )
                if not hold_res.get("held"):
                    return {"proposed": False, "message": hold_res.get("message", "Unable to hold slot.")}
                self.booking_proposal = {
                    "doctor_id": candidate.doctor_id,
                    "doctor_name": candidate.name,
                    "doctor_type": args.doctor_type,
                    "appointment_date": date_str,
                    "slot": args.slot,
                    "hold_token": hold_res.get("hold_token"),
                    "patient_name": profile.full_name,
                    "requires_explicit_confirmation": True,
                }
                return {
                    "proposed": True,
                    "booking_proposal": self.booking_proposal,
                    "note": "Ask the patient to review and click Confirm Appointment in the UI to finalize.",
                }

        except ValidationError as exc:
            return {"error": f"Invalid tool arguments: {exc.errors()[0].get('msg', 'validation failed')}"}
        except Exception as exc:
            return {"error": f"Tool execution error: {type(exc).__name__}"}

        return {"error": "Unhandled tool."}
