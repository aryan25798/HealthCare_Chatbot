"""Pydantic v2 validation schemas for triage requests, decisions, and responses."""

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


PriorityLevel = Literal["EMERGENCY", "HIGH", "NORMAL"]
RouteType = Literal["EMERGENCY", "GENERAL", "SPECIALIST"]
SpecialtyType = Literal[
    "cardiology",
    "dermatology",
    "orthopedics",
    "neurology",
    "ENT",
    "gastroenterology",
    "pediatrics",
]
ResponseType = Literal["PHYSICIAN", "SPECIALIST", "EMERGENCY", "REFER"]
SourceUsedType = Literal["EXCEL", "DB", "NONE"]
LogStatusType = Literal["SUCCESS", "FAILED", "REFER", "EMERGENCY"]


class ChatRequest(BaseModel):
    """Incoming patient triage request."""

    patient_id: str = Field(..., min_length=1, max_length=64)
    age: int = Field(..., ge=0, le=120)
    gender: Literal["M", "F", "O"]
    problem: str = Field(..., min_length=1, max_length=1000)
    days_suffering: int = Field(..., ge=0)
    other_diseases: list[str] = Field(default_factory=list)
    confirm_appointment: bool = False
    selected_slot: Optional[str] = Field(default=None, max_length=64)

    @field_validator("patient_id", "problem")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace only.")
        return stripped

    @field_validator("other_diseases")
    @classmethod
    def clean_diseases(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if isinstance(item, str) and item.strip()]


class RouterDecision(BaseModel):
    """Structured triage decision returned by RouterService implementations."""

    priority: PriorityLevel
    route: RouteType
    specialty: Optional[SpecialtyType] = None
    reason: str = Field(..., min_length=1, max_length=500)
    is_medical: bool = True


class DoctorCandidate(BaseModel):
    """Internal representation of a doctor retrieved from a single data source."""

    doctor_id: str
    name: str
    qualification_or_specialty: str
    description: str
    available_slots: list[str]
    source: Literal["EXCEL", "DB"]


class DoctorInfo(BaseModel):
    """Public doctor details returned in API responses."""

    name: str
    qualification_or_specialty: str
    description: str
    available_slots: list[str] = Field(default_factory=list)


class AppointmentStatus(BaseModel):
    """Appointment booking outcome when confirmation is requested."""

    booked: bool
    appointment_id: Optional[int] = None
    booking_ref: Optional[str] = None
    doctor_id: Optional[str] = None
    appointment_date: Optional[str] = None
    slot: Optional[str] = None
    status: Optional[str] = None
    message: str


class ChatResponse(BaseModel):
    """Structured API response for POST /api/chat."""

    type: ResponseType
    doctor: Optional[DoctorInfo] = None
    procedure: list[str]
    priority: PriorityLevel
    disclaimer: str = "This is not a medical diagnosis."
    appointment: Optional[AppointmentStatus] = None
    emergency_contacts: Optional[dict[str, str]] = None


class SessionCreateRequest(BaseModel):
    """Request to create an isolated personal or kiosk session."""

    mode: Literal["personal", "kiosk"] = "personal"


class SessionResponse(BaseModel):
    """Session metadata returned to the client (never includes other patients' data)."""

    session_token: str
    patient_id: str
    mode: Literal["personal", "kiosk"]
    expires_in_seconds: int


class AppointmentRecord(BaseModel):
    """Patient-scoped appointment record."""

    id: int
    booking_ref: Optional[str] = None
    patient_id: str
    patient_name: Optional[str] = None
    patient_mobile: Optional[str] = None
    doctor_id: str
    doctor_name: str
    doctor_type: str
    department: str = "General Medicine"
    branch: str = "Main Campus"
    consultation_type: str = "In-Person"
    consultation_fee: int = 500
    appointment_date: str = ""
    slot: str
    status: str = "CONFIRMED"
    booking_source: str = "PATIENT_WEB"
    notes: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ConverseRequest(BaseModel):
    """Natural-language conversational request to the AI agent."""

    message: str = Field(..., min_length=1, max_length=1000)
    provider: Optional[Literal["openai", "gemini"]] = None
    model: Optional[str] = Field(default=None, max_length=64)

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message must not be empty.")
        return stripped


class ConverseResponse(BaseModel):
    """Response from the conversational AI agent."""

    reply: str
    provider: str
    model: str
    duration_ms: int = 0
    emergency: bool = False
    emergency_contacts: Optional[dict[str, str]] = None
    doctor: Optional[dict] = None
    doctors: list[dict] = Field(default_factory=list)
    patient_profile_required: bool = False
    booking_proposal: Optional[dict] = None
    tools_invoked: list[str] = Field(default_factory=list)
    token_usage: Optional[dict[str, int]] = None
    disclaimer: str = "This is not a medical diagnosis."


class ConfirmBookingRequest(BaseModel):
    """Explicit patient confirmation to book a specific doctor slot."""

    doctor_id: str = Field(..., min_length=1, max_length=64)
    doctor_type: Literal["GENERAL", "SPECIALIST"]
    slot: str = Field(..., min_length=1, max_length=64)
    appointment_date: Optional[str] = Field(default=None, max_length=16)
    idempotency_key: Optional[str] = Field(default=None, max_length=80)


class RescheduleBookingRequest(BaseModel):
    """Request to move an existing appointment to another open slot."""

    slot: str = Field(..., min_length=1, max_length=64)
    appointment_date: Optional[str] = Field(default=None, max_length=16)

    @field_validator("slot")
    @classmethod
    def slot_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Slot must not be empty.")
        return stripped


class AppointmentCancelResponse(BaseModel):
    """Confirmation of appointment cancellation."""

    cancelled: bool
    appointment_id: int
    message: str


KnowledgeCategory = Literal[
    "departments",
    "diagnostics",
    "insurance",
    "visiting",
    "preparation",
    "general",
]


class KnowledgeDocCreate(BaseModel):
    """Admin request to create a clinician/operations-verified hospital knowledge entry."""

    title: str = Field(..., min_length=3, max_length=160)
    category: KnowledgeCategory = "general"
    content: str = Field(..., min_length=10, max_length=2000)
    verified_by: str = Field(..., min_length=2, max_length=120)


class KnowledgeDocOut(BaseModel):
    """Hospital knowledge document record."""

    id: int
    title: str
    category: str
    content: str
    verified_by: str
    active: bool
    updated_at: datetime

    model_config = {"from_attributes": True}


class StaffLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class StaffLoginResponse(BaseModel):
    token: str
    username: str
    full_name: str
    role: Literal["ADMIN", "RECEPTIONIST", "DOCTOR", "STAFF"]
    must_change_password: bool = False
    expires_in_seconds: int


class StaffUserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class StaffUserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["STAFF", "ADMIN"] = "STAFF"


class SpecialistCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    specialty: SpecialtyType
    description: str = Field(..., min_length=5, max_length=500)
    available_slots: list[str] = Field(..., min_length=1)


class SpecialistOut(BaseModel):
    id: int
    name: str
    specialty: str
    description: str
    available_slots: str
    active: bool

    model_config = {"from_attributes": True}


class AiUsageOut(BaseModel):
    id: int
    timestamp: datetime
    patient_id: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    duration_ms: int
    success: bool

    model_config = {"from_attributes": True}


class PatientProfileIn(BaseModel):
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
    preferred_doctor: Optional[str] = Field(default=None, max_length=120)


class PatientProfileOut(BaseModel):
    id: int
    patient_id: str
    full_name: str
    age: Optional[int] = None
    date_of_birth: Optional[str] = None
    mobile: str
    email: Optional[str] = None
    gender: Optional[str] = None
    is_existing_patient: bool
    existing_mrn: Optional[str] = None
    guardian_name: Optional[str] = None
    guardian_relation: Optional[str] = None
    preferred_date: Optional[str] = None
    preferred_time: Optional[str] = None
    preferred_doctor: Optional[str] = None
    active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class SlotHoldRequest(BaseModel):
    doctor_id: str = Field(..., min_length=1, max_length=64)
    doctor_type: Literal["GENERAL", "SPECIALIST"]
    appointment_date: str = Field(..., min_length=8, max_length=16)
    slot: str = Field(..., min_length=1, max_length=64)


class GeneralPhysicianCreate(BaseModel):
    doctor_id: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    qualification: str = Field(..., min_length=2, max_length=160)
    department: str = Field(default="General Medicine", max_length=80)
    experience_years: int = Field(default=5, ge=0, le=70)
    contact_info: Optional[str] = Field(default=None, max_length=120)
    branch: str = Field(default="Main Campus", max_length=80)
    consultation_fee: int = Field(default=500, ge=0, le=50000)
    consultation_type: str = Field(default="In-Person", max_length=32)
    consultation_duration_mins: int = Field(default=15, ge=5, le=120)
    buffer_mins: int = Field(default=5, ge=0, le=60)
    available_days: str = Field(default="Mon-Sat", max_length=120)
    slot_times: str = Field(default="09:00 AM, 11:30 AM, 04:00 PM", max_length=500)
    description: str = Field(..., min_length=5, max_length=500)


class GeneralPhysicianOut(BaseModel):
    id: int
    doctor_id: str
    name: str
    qualification: str
    department: str
    experience_years: int
    branch: str
    consultation_fee: int
    consultation_type: str
    consultation_duration_mins: int
    buffer_mins: int
    available_days: str
    slot_times: str
    description: str
    active: bool
    sync_version: int
    last_synced_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class DoctorLeaveCreate(BaseModel):
    doctor_id: str = Field(..., min_length=2, max_length=64)
    doctor_type: Literal["GENERAL", "SPECIALIST"]
    start_date: str = Field(..., min_length=8, max_length=16)
    end_date: str = Field(..., min_length=8, max_length=16)
    start_time: Optional[str] = Field(default=None, max_length=16)
    end_time: Optional[str] = Field(default=None, max_length=16)
    reason: str = Field(..., min_length=2, max_length=200)
    leave_type: str = Field(default="LEAVE", max_length=32)


class DoctorLeaveOut(BaseModel):
    id: int
    doctor_id: str
    doctor_type: str
    start_date: str
    end_date: str
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    reason: str
    leave_type: str
    active: bool
    created_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


class HolidayCreate(BaseModel):
    holiday_date: str = Field(..., min_length=8, max_length=16)
    branch: str = Field(default="ALL", max_length=80)
    name: str = Field(..., min_length=2, max_length=120)


class HolidayOut(BaseModel):
    id: int
    holiday_date: str
    branch: str
    name: str
    active: bool

    model_config = {"from_attributes": True}


class ScheduleSettingsUpdate(BaseModel):
    max_advance_days: int = Field(..., ge=1, le=365)
    min_notice_minutes: int = Field(..., ge=0, le=1440)
    hold_ttl_seconds: int = Field(..., ge=60, le=1800)


class AdminAppointmentCreate(BaseModel):
    patient_id: str = Field(..., min_length=1, max_length=64)
    patient_name: str = Field(..., min_length=2, max_length=120)
    patient_mobile: str = Field(..., min_length=10, max_length=24)
    doctor_id: str = Field(..., min_length=2, max_length=64)
    doctor_type: Literal["GENERAL", "SPECIALIST"]
    appointment_date: str = Field(..., min_length=8, max_length=16)
    slot: str = Field(..., min_length=1, max_length=64)
    notes: Optional[str] = Field(default=None, max_length=500)


class AdminAppointmentStatusUpdate(BaseModel):
    status: Literal["PENDING", "CONFIRMED", "CANCELLED", "COMPLETED", "NO_SHOW"]
    notes: Optional[str] = Field(default=None, max_length=500)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class LogEntry(BaseModel):
    """Read-only triage audit log record."""

    id: int
    timestamp: datetime
    patient_id: str
    route: str
    priority: str
    source_used: str
    doctor_id: Optional[str] = None
    status: str
    duration_ms: int
    error_message: Optional[str] = None

    model_config = {"from_attributes": True}
