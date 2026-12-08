"""Policy-enforced, authenticated MCP server exposing safe healthcare tools."""

from pathlib import Path
import secrets
from typing import Literal, Optional
import openpyxl
from mcp.server.fastmcp import FastMCP
from sqlalchemy import func, select

from app.config import get_settings
from app.database.session import SessionLocal, init_db
from app.models.specialist import Specialist
from app.schemas.triage import ChatRequest, RouterDecision, SpecialtyType
from app.services.appointment_service import AppointmentService
from app.services.dispatcher import Dispatcher
from app.services.emergency_checker import EmergencySafetyChecker
from app.services.gemini_router import GeminiRouter
from app.services.logging_service import LoggingService
from app.services.openai_router import HybridTriageRouter, OpenAIRouter
from app.services.rule_based_router import RuleBasedRouter
from app.sources.db_specialist_source import DbSpecialistSource
from app.sources.excel_gp_source import EXCEL_HEADERS, ExcelGpSource, ensure_sample_gp_excel
from scripts.seed_specialists import seed_specialists


mcp = FastMCP("careroute-healthcare-mcp")


def _ensure_initialized() -> None:
    """Initialize SQLite schema, sample GP Excel, and specialist seed data."""
    settings = get_settings()
    init_db()
    ensure_sample_gp_excel(Path(settings.gp_excel_path))
    with SessionLocal() as db:
        seed_specialists(db)


def _authorize_mcp(auth_token: Optional[str]) -> None:
    """Enforce MCP client authentication when MCP_AUTH_TOKEN is configured."""
    expected = get_settings().mcp_auth_token
    if expected:
        if not auth_token or not secrets.compare_digest(auth_token.strip(), expected):
            raise PermissionError("Unauthorized MCP client token.")


def _authorize_staff(staff_token: Optional[str]) -> None:
    """Enforce staff role for audit log access over MCP."""
    expected = get_settings().staff_api_token
    if not expected or not staff_token or not secrets.compare_digest(staff_token.strip(), expected):
        raise PermissionError("Unauthorized: valid staff_token required for audit logs.")


def _build_router() -> HybridTriageRouter:
    settings = get_settings()
    emergency_checker = EmergencySafetyChecker()
    rule_router = RuleBasedRouter(emergency_checker=emergency_checker)
    openai_router = (
        OpenAIRouter(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            timeout_seconds=settings.openai_timeout_seconds,
        )
        if settings.is_openai_configured
        else None
    )
    gemini_router = (
        GeminiRouter(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.openai_timeout_seconds,
        )
        if settings.is_gemini_configured
        else None
    )
    return HybridTriageRouter(
        emergency_checker=emergency_checker,
        openai_router=openai_router,
        gemini_router=gemini_router,
        rule_based_router=rule_router,
        primary_provider=settings.ai_provider,
        llm_enabled=settings.is_any_llm_configured,
    )


@mcp.tool()
def triage_symptom_check(
    age: int,
    gender: Literal["M", "F", "O"],
    problem: str,
    days_suffering: int = 1,
    other_diseases: Optional[list[str]] = None,
    auth_token: Optional[str] = None,
) -> dict:
    """Analyze symptoms safely using EmergencySafetyChecker + AI/RuleBasedRouter."""
    _authorize_mcp(auth_token)
    req = ChatRequest(
        patient_id="MCP-CHECK",
        age=age,
        gender=gender,
        problem=problem,
        days_suffering=days_suffering,
        other_diseases=other_diseases or [],
        confirm_appointment=False,
    )
    decision = _build_router().decide(req)
    return decision.model_dump()


@mcp.tool()
def lookup_doctor_by_route(
    route: Literal["EMERGENCY", "GENERAL", "SPECIALIST"],
    specialty: Optional[SpecialtyType] = None,
    priority: Literal["EMERGENCY", "HIGH", "NORMAL"] = "NORMAL",
    reason: str = "MCP routed lookup",
    auth_token: Optional[str] = None,
) -> dict:
    """Retrieve at most one doctor using the strict one-source-only Dispatcher."""
    _authorize_mcp(auth_token)
    _ensure_initialized()
    settings = get_settings()
    decision = RouterDecision(
        priority="EMERGENCY" if route == "EMERGENCY" else priority,
        route=route,
        specialty=specialty if route == "SPECIALIST" else None,
        reason=reason,
        is_medical=True,
    )
    with SessionLocal() as db:
        dispatcher = Dispatcher(
            gp_source=ExcelGpSource(settings.gp_excel_path),
            specialist_source=DbSpecialistSource(db),
            emergency_number=settings.emergency_number,
            ambulance_number=settings.ambulance_number,
        )
        result = dispatcher.dispatch(decision)
        unbooked = (
            AppointmentService(db).get_unbooked_slots(result.doctor)
            if result.doctor is not None
            else []
        )
        doctor_payload = result.doctor.model_dump() if result.doctor else None
        if doctor_payload is not None:
            doctor_payload["available_slots"] = unbooked
        return {
            "response_type": result.response_type,
            "source_used": result.source_used,
            "status": result.status,
            "doctor": doctor_payload,
            "procedure": result.procedure,
            "disclaimer": "This is not a medical diagnosis.",
        }


@mcp.tool()
def list_gp_doctors_readonly(auth_token: Optional[str] = None) -> list[dict]:
    """Read-only list of active General Physicians from gp_doctors.xlsx."""
    _authorize_mcp(auth_token)
    _ensure_initialized()
    settings = get_settings()
    excel_path = Path(settings.gp_excel_path)
    workbook = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    doctors: list[dict] = []
    try:
        sheet = workbook.active
        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(col).strip() if col is not None else "" for col in rows[0]]
        idx = {name: pos for pos, name in enumerate(headers)}
        if not set(EXCEL_HEADERS).issubset(idx.keys()):
            return []

        for row in rows[1:]:
            if not row or all(cell is None for cell in row):
                continue
            active_val = row[idx["active"]]
            is_active = active_val is True or str(active_val).strip().lower() in {"true", "1", "yes"}
            if not is_active:
                continue
            doctors.append(
                {
                    "doctor_id": str(row[idx["doctor_id"]]).strip(),
                    "name": str(row[idx["name"]]).strip(),
                    "qualification": str(row[idx["qualification"]]).strip(),
                    "available_days": str(row[idx["available_days"]]).strip(),
                    "slot_times": str(row[idx["slot_times"]]).strip(),
                    "description": str(row[idx["description"]]).strip(),
                }
            )
        return doctors
    finally:
        workbook.close()


@mcp.tool()
def list_specialists_readonly(
    specialty: Optional[str] = None,
    auth_token: Optional[str] = None,
) -> list[dict]:
    """Read-only parameterized query of active specialists from SQLite/PostgreSQL."""
    _authorize_mcp(auth_token)
    _ensure_initialized()
    with SessionLocal() as db:
        stmt = select(Specialist).where(Specialist.active.is_(True))
        if specialty and specialty.strip():
            stmt = stmt.where(func.lower(Specialist.specialty) == specialty.strip().lower())
        stmt = stmt.order_by(Specialist.id.asc())
        rows = db.execute(stmt).scalars().all()
        return [
            {
                "doctor_id": f"SP{row.id:03d}",
                "name": row.name,
                "specialty": row.specialty,
                "description": row.description,
                "available_slots": row.available_slots,
            }
            for row in rows
        ]


@mcp.tool()
def book_appointment_confirmed(
    patient_id: str,
    doctor_id: str,
    doctor_type: Literal["GENERAL", "SPECIALIST"],
    confirm_appointment: bool = False,
    selected_slot: Optional[str] = None,
    auth_token: Optional[str] = None,
) -> dict:
    """Book a slot ONLY when confirm_appointment=True. Never modifies Excel."""
    _authorize_mcp(auth_token)
    if not confirm_appointment:
        return {
            "booked": False,
            "doctor_id": doctor_id,
            "slot": None,
            "message": "Explicit confirmation required: set confirm_appointment=True to book.",
        }

    _ensure_initialized()
    settings = get_settings()
    with SessionLocal() as db:
        candidate = None
        if doctor_type == "GENERAL":
            gp = ExcelGpSource(settings.gp_excel_path).get_available_gp()
            if gp and gp.doctor_id == doctor_id:
                candidate = gp
        elif doctor_type == "SPECIALIST":
            import re
            match = re.fullmatch(r"SP(\d+)", (doctor_id or "").strip())
            if match:
                spec_row = db.execute(
                    select(Specialist).where(
                        Specialist.id == int(match.group(1)),
                        Specialist.active.is_(True),
                    )
                ).scalars().first()
                if spec_row is not None:
                    candidate = DbSpecialistSource(db).get_specialist_by_specialty(spec_row.specialty)

        if candidate is None:
            return {
                "booked": False,
                "doctor_id": doctor_id,
                "slot": None,
                "message": f"Active doctor {doctor_id} not found in {doctor_type} source.",
            }

        status = AppointmentService(db).book_first_available_slot(
            patient_id=patient_id.strip() or "MCP-PATIENT",
            doctor=candidate,
            doctor_type=doctor_type,
            selected_slot=selected_slot,
        )
        LoggingService(db).record(
            patient_id=patient_id.strip() or "MCP-PATIENT",
            route=doctor_type,
            priority="NORMAL",
            source_used="EXCEL" if doctor_type == "GENERAL" else "DB",
            doctor_id=doctor_id,
            status="SUCCESS" if status.booked else "FAILED",
            duration_ms=0,
            error_message=None if status.booked else status.message,
        )
        return status.model_dump()


@mcp.tool()
def get_audit_logs_readonly(
    patient_id: Optional[str] = None,
    limit: int = 50,
    auth_token: Optional[str] = None,
    staff_token: Optional[str] = None,
) -> list[dict]:
    """Staff-only read-only sanitized triage audit logs (no full symptom text or secrets)."""
    _authorize_mcp(auth_token)
    _authorize_staff(staff_token)
    _ensure_initialized()
    safe_limit = max(1, min(limit, 200))
    with SessionLocal() as db:
        entries = LoggingService(db).get_logs(patient_id=patient_id, limit=safe_limit)
        return [
            {
                "id": e.id,
                "timestamp": e.timestamp.isoformat(),
                "patient_id": e.patient_id,
                "route": e.route,
                "priority": e.priority,
                "source_used": e.source_used,
                "doctor_id": e.doctor_id,
                "status": e.status,
                "duration_ms": e.duration_ms,
                "error_message": e.error_message,
            }
            for e in entries
        ]


if __name__ == "__main__":
    mcp.run(transport="stdio")
