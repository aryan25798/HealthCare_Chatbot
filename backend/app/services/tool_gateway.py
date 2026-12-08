"""Policy-controlled Tool & MCP Gateway enforcing least-privilege hospital access."""

import json
import re
from typing import Any, Optional
import openpyxl
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.hospital_adapter import HospitalBookingAdapter, get_hospital_adapter
from app.config import Settings
from app.schemas.triage import DoctorCandidate, KnowledgeCategory, SpecialtyType
from app.services.appointment_service import AppointmentService
from app.services.knowledge_service import HospitalKnowledgeService
from app.services.logging_service import LoggingService


class SearchKnowledgeArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=200)
    category: Optional[KnowledgeCategory] = None


class SearchSpecialistsArgs(BaseModel):
    specialty: SpecialtyType


class CheckAvailabilityArgs(BaseModel):
    doctor_id: str = Field(..., min_length=1, max_length=64)
    doctor_type: str = Field(..., pattern="^(GENERAL|SPECIALIST)$")


class ProposeBookingArgs(BaseModel):
    doctor_id: str = Field(..., min_length=1, max_length=64)
    doctor_name: str = Field(..., min_length=1, max_length=120)
    doctor_type: str = Field(..., pattern="^(GENERAL|SPECIALIST)$")
    slot: str = Field(..., min_length=1, max_length=64)


def _sanitize_untrusted_text(value: str) -> str:
    """Strip control/prompt-injection characters from retrieved directory text."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))
    return cleaned.strip()[:300]


TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "get_hospital_info",
        "description": "Retrieve CareRoute hospital departments, OPD hours, and emergency contact numbers.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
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
        "description": "Search active General Physicians from the hospital GP Excel directory. Use ONLY after assessing that the patient needs a general physician.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "search_specialists",
        "description": "Search active Specialist doctors from the hospital database for a specific specialty. Use ONLY after assessing that the patient needs a specialist.",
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
                }
            },
            "required": ["specialty"],
        },
    },
    {
        "name": "check_appointment_availability",
        "description": "Check real unbooked appointment slots for a specific doctor_id and doctor_type (GENERAL or SPECIALIST).",
        "parameters": {
            "type": "object",
            "properties": {
                "doctor_id": {"type": "string"},
                "doctor_type": {"type": "string", "enum": ["GENERAL", "SPECIALIST"]},
            },
            "required": ["doctor_id", "doctor_type"],
        },
    },
    {
        "name": "propose_appointment_booking",
        "description": "Prepare an appointment confirmation proposal for a patient-selected doctor and unbooked slot. Does NOT book until the patient clicks Confirm.",
        "parameters": {
            "type": "object",
            "properties": {
                "doctor_id": {"type": "string"},
                "doctor_name": {"type": "string"},
                "doctor_type": {"type": "string", "enum": ["GENERAL", "SPECIALIST"]},
                "slot": {"type": "string"},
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
        self.last_slots: list[str] = []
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
                self._doctor_source_used = "EXCEL"
                gp = self.adapter.find_general_physician()
                if gp is None:
                    self.logger.record(
                        patient_id=self.patient_id,
                        route="GENERAL",
                        priority="NORMAL",
                        source_used="EXCEL",
                        status="REFER",
                        duration_ms=0,
                    )
                    return {"found": False, "message": "No active GP available. Refer to nearest hospital OPD."}
                slots = self.adapter.get_unbooked_slots(gp)
                doc = {
                    "doctor_id": gp.doctor_id,
                    "name": _sanitize_untrusted_text(gp.name),
                    "qualification_or_specialty": _sanitize_untrusted_text(gp.qualification_or_specialty),
                    "description": _sanitize_untrusted_text(gp.description),
                    "doctor_type": "GENERAL",
                    "available_slots": slots,
                }
                self.last_doctor = doc
                self.last_slots = slots
                self.logger.record(
                    patient_id=self.patient_id,
                    route="GENERAL",
                    priority="NORMAL",
                    source_used="EXCEL",
                    doctor_id=gp.doctor_id,
                    status="SUCCESS",
                    duration_ms=0,
                )
                return {"found": True, "doctor": doc}

            if tool_name == "search_specialists":
                if self._doctor_source_used == "EXCEL":
                    return {"error": "Policy violation: cannot query Specialist DB after querying GP Excel in the same turn."}
                args = SearchSpecialistsArgs.model_validate(raw_args)
                self._doctor_source_used = "DB"
                spec = self.adapter.find_specialist(args.specialty)
                if spec is None:
                    self.logger.record(
                        patient_id=self.patient_id,
                        route="SPECIALIST",
                        priority="NORMAL",
                        source_used="DB",
                        status="REFER",
                        duration_ms=0,
                    )
                    return {"found": False, "message": f"No active {args.specialty} specialist available."}
                slots = self.adapter.get_unbooked_slots(spec)
                doc = {
                    "doctor_id": spec.doctor_id,
                    "name": _sanitize_untrusted_text(spec.name),
                    "qualification_or_specialty": _sanitize_untrusted_text(spec.qualification_or_specialty),
                    "description": _sanitize_untrusted_text(spec.description),
                    "doctor_type": "SPECIALIST",
                    "available_slots": slots,
                }
                self.last_doctor = doc
                self.last_slots = slots
                self.logger.record(
                    patient_id=self.patient_id,
                    route="SPECIALIST",
                    priority="NORMAL",
                    source_used="DB",
                    doctor_id=spec.doctor_id,
                    status="SUCCESS",
                    duration_ms=0,
                )
                return {"found": True, "doctor": doc}

            if tool_name == "check_appointment_availability":
                args = CheckAvailabilityArgs.model_validate(raw_args)
                candidate = (
                    self._find_gp_by_id(args.doctor_id)
                    if args.doctor_type == "GENERAL"
                    else self._find_specialist_by_id(args.doctor_id)
                )
                if candidate is None:
                    return {"found": False, "available_slots": [], "message": "Doctor not found."}
                slots = self.adapter.get_unbooked_slots(candidate)
                self.last_slots = slots
                return {"found": True, "doctor_id": candidate.doctor_id, "available_slots": slots}

            if tool_name == "propose_appointment_booking":
                args = ProposeBookingArgs.model_validate(raw_args)
                candidate = (
                    self._find_gp_by_id(args.doctor_id)
                    if args.doctor_type == "GENERAL"
                    else self._find_specialist_by_id(args.doctor_id)
                )
                if candidate is None:
                    return {"proposed": False, "message": "Doctor not found."}
                slots = self.adapter.get_unbooked_slots(candidate)
                if args.slot not in slots:
                    return {
                        "proposed": False,
                        "message": f"Slot {args.slot} is not available. Available slots: {', '.join(slots) or 'None'}.",
                    }
                self.booking_proposal = {
                    "doctor_id": candidate.doctor_id,
                    "doctor_name": candidate.name,
                    "doctor_type": args.doctor_type,
                    "slot": args.slot,
                    "requires_explicit_confirmation": True,
                }
                return {
                    "proposed": True,
                    "booking_proposal": self.booking_proposal,
                    "note": "Ask the patient to click Confirm Appointment in the UI to finalize.",
                }

        except ValidationError as exc:
            return {"error": f"Invalid tool arguments: {exc.errors()[0].get('msg', 'validation failed')}"}
        except Exception as exc:
            return {"error": f"Tool execution error: {type(exc).__name__}"}

        return {"error": "Unhandled tool."}
