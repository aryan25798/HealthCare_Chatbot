"""HTTP endpoints for patient sessions, triage, appointments, and staff-only audit logs."""

import json
import secrets
import time
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.hospital_adapter import get_hospital_adapter
from app.config import Settings, get_settings
from app.database.session import get_db
from app.models.ai_usage import AiUsageLog
from app.models.patient_session import PatientSession
from app.models.specialist import Specialist
from app.models.staff import StaffUser
from app.schemas.triage import (
    AiUsageOut,
    AppointmentCancelResponse,
    AppointmentRecord,
    AppointmentStatus,
    ChatRequest,
    ChatResponse,
    ConfirmBookingRequest,
    ConverseRequest,
    ConverseResponse,
    KnowledgeDocCreate,
    KnowledgeDocOut,
    LogEntry,
    RescheduleBookingRequest,
    SessionCreateRequest,
    SessionResponse,
    SpecialistCreate,
    SpecialistOut,
    StaffLoginRequest,
    StaffLoginResponse,
    StaffUserCreate,
    StaffUserOut,
)
from app.services.agent_orchestrator import AgentOrchestrator, ProviderUnavailableError
from app.services.appointment_service import AppointmentService
from app.services.conversation_service import ConversationManager
from app.services.dispatcher import Dispatcher
from app.services.emergency_checker import EmergencySafetyChecker
from app.services.gemini_router import GeminiRouter
from app.services.knowledge_service import HospitalKnowledgeService
from app.services.logging_service import LoggingService
from app.services.patient_service import PatientService
from app.services.openai_router import HybridTriageRouter, OpenAIRouter
from app.services.retention_service import RetentionService
from app.services.rule_based_router import RuleBasedRouter
from app.services.session_service import SessionService
from app.services.staff_auth_service import STAFF_SESSION_TTL_SECONDS, StaffAuthService
from app.services.tool_gateway import PolicyControlledToolGateway
from app.sources.db_specialist_source import DbSpecialistSource
from app.sources.excel_gp_source import ExcelGpSource


router = APIRouter(prefix="/api", tags=["triage"])


def get_gp_source(settings: Settings = Depends(get_settings)) -> ExcelGpSource:
    """Dependency provider for ExcelGpSource."""
    return ExcelGpSource(settings.gp_excel_path)


def get_specialist_source(db: Session = Depends(get_db)) -> DbSpecialistSource:
    """Dependency provider for DbSpecialistSource."""
    return DbSpecialistSource(db)


def get_triage_router(settings: Settings = Depends(get_settings)) -> HybridTriageRouter:
    """Dependency provider for HybridTriageRouter."""
    emergency_checker = EmergencySafetyChecker()
    rule_router = RuleBasedRouter(emergency_checker=emergency_checker)
    ai_router = None
    gemini_router = None
    if settings.is_openai_configured:
        ai_router = OpenAIRouter(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            timeout_seconds=settings.openai_timeout_seconds,
        )
    if settings.is_gemini_configured:
        gemini_router = GeminiRouter(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.openai_timeout_seconds,
        )
    return HybridTriageRouter(
        emergency_checker=emergency_checker,
        openai_router=ai_router,
        gemini_router=gemini_router,
        rule_based_router=rule_router,
        primary_provider=settings.ai_provider,
        llm_enabled=settings.is_any_llm_configured,
    )


def _session_ttl(mode: str, settings: Settings) -> int:
    return (
        settings.kiosk_idle_timeout_seconds
        if mode == "kiosk"
        else settings.personal_session_ttl_seconds
    )


def require_patient_session(
    x_patient_session: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PatientSession:
    """Validate an active patient session token."""
    if not x_patient_session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Active patient session required.",
        )
    svc = SessionService(db)
    session = svc.validate_session(x_patient_session)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Patient session expired or terminated.",
        )
    # Refresh TTL on valid activity
    refreshed = svc.validate_session(
        x_patient_session,
        refresh_ttl_seconds=_session_ttl(session.mode, settings),
    )
    return refreshed or session


def _extract_staff_token(
    x_staff_token: Optional[str],
    authorization: Optional[str],
) -> Optional[str]:
    if x_staff_token and x_staff_token.strip():
        return x_staff_token.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def require_staff_role(
    x_staff_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    x_patient_session: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Optional[StaffUser]:
    """Enforce staff/admin authentication via StaffSession OR legacy STAFF_API_TOKEN."""
    candidate = _extract_staff_token(x_staff_token, authorization)

    if not candidate:
        if x_patient_session:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Patient sessions are not permitted to access staff audit logs.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Staff authentication required.",
        )

    staff_user = StaffAuthService(db).validate_session(candidate)
    if staff_user is not None:
        return staff_user

    expected = settings.staff_api_token
    if expected and secrets.compare_digest(candidate, expected):
        return None

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Invalid staff credentials.",
    )


def require_admin_role(
    x_staff_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> StaffUser:
    """Strictly require an authenticated ADMIN StaffUser session."""
    candidate = _extract_staff_token(x_staff_token, authorization)
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator authentication required.",
        )
    user = StaffAuthService(db).validate_session(candidate)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired administrator session.",
        )
    if user.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required.",
        )
    return user


@router.post("/sessions", response_model=SessionResponse)
def create_patient_session(
    payload: SessionCreateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SessionResponse:
    """Create an isolated server-side session for personal or hospital kiosk mode."""
    ttl = _session_ttl(payload.mode, settings)
    raw_token, row = SessionService(db).create_session(mode=payload.mode, ttl_seconds=ttl)
    return SessionResponse(
        session_token=raw_token,
        patient_id=row.patient_id,
        mode=payload.mode,
        expires_in_seconds=ttl,
    )


@router.get("/sessions/current", response_model=SessionResponse)
def get_current_session(
    session: PatientSession = Depends(require_patient_session),
    settings: Settings = Depends(get_settings),
) -> SessionResponse:
    """Verify and refresh the active patient session."""
    ttl = _session_ttl(session.mode, settings)
    return SessionResponse(
        session_token="active",
        patient_id=session.patient_id,
        mode="kiosk" if session.mode == "kiosk" else "personal",
        expires_in_seconds=ttl,
    )


@router.delete("/sessions/current")
def terminate_current_session(
    x_patient_session: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    """Immediately invalidate the current patient session (used by kiosk End Session)."""
    if not x_patient_session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Active patient session required.",
        )
    terminated = SessionService(db).invalidate_session(x_patient_session)
    if not terminated:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session not found or already terminated.",
        )
    return {"terminated": True}


@router.get("/appointments/me", response_model=list[AppointmentRecord])
def list_my_appointments(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
) -> list[AppointmentRecord]:
    """Return paginated appointments scoped strictly to the authenticated patient session."""
    rows = AppointmentService(db).get_patient_appointments(
        session.patient_id, limit=limit, offset=offset
    )
    return [AppointmentRecord.model_validate(row) for row in rows]


@router.post("/chat", response_model=ChatResponse)
def triage_chat(
    request: ChatRequest,
    x_patient_session: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
    gp_source: ExcelGpSource = Depends(get_gp_source),
    specialist_source: DbSpecialistSource = Depends(get_specialist_source),
    triage_router: HybridTriageRouter = Depends(get_triage_router),
    settings: Settings = Depends(get_settings),
) -> ChatResponse:
    """Analyze patient symptoms, route via one-source dispatcher, optionally book appointment, and log."""
    if x_patient_session:
        session = SessionService(db).validate_session(
            x_patient_session,
            refresh_ttl_seconds=_session_ttl("personal", settings),
        )
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Patient session expired or terminated.",
            )
        if request.patient_id != session.patient_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot submit triage or book appointments for another patient ID.",
            )
    elif settings.require_patient_session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Active patient session required.",
        )

    started = time.perf_counter()
    logger = LoggingService(db)

    try:
        decision = triage_router.decide(request)
        dispatcher = Dispatcher(
            gp_source=gp_source,
            specialist_source=specialist_source,
            emergency_number=settings.emergency_number,
            ambulance_number=settings.ambulance_number,
        )
        dispatch_result = dispatcher.dispatch(decision)

        appointment_service = AppointmentService(db)
        appointment_status = None
        log_status = dispatch_result.status
        error_message = None

        if request.confirm_appointment and dispatch_result.doctor is not None:
            appointment_status = appointment_service.book_first_available_slot(
                patient_id=request.patient_id,
                doctor=dispatch_result.doctor,
                doctor_type=decision.route,
                selected_slot=request.selected_slot,
            )
            if not appointment_status.booked:
                log_status = "FAILED"
                error_message = appointment_status.message

        unbooked_slots = (
            appointment_service.get_unbooked_slots(dispatch_result.doctor)
            if dispatch_result.doctor is not None
            else []
        )

        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.record(
            patient_id=request.patient_id,
            route=decision.route,
            priority=decision.priority,
            source_used=dispatch_result.source_used,
            doctor_id=dispatch_result.doctor.doctor_id if dispatch_result.doctor else None,
            status=log_status,
            duration_ms=duration_ms,
            error_message=error_message,
        )

        return ChatResponse(
            type=dispatch_result.response_type,
            doctor=dispatch_result.to_doctor_info(unbooked_slots=unbooked_slots),
            procedure=dispatch_result.procedure,
            priority=decision.priority,
            disclaimer="This is not a medical diagnosis.",
            appointment=appointment_status,
            emergency_contacts=(
                {
                    "emergency": settings.emergency_number,
                    "ambulance": settings.ambulance_number,
                }
                if dispatch_result.response_type == "EMERGENCY"
                else None
            ),
        )
    except Exception as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.record(
            patient_id=request.patient_id,
            route="NONE",
            priority="NORMAL",
            source_used="NONE",
            doctor_id=None,
            status="FAILED",
            duration_ms=duration_ms,
            error_message=f"Internal triage error: {type(exc).__name__}",
        )
        raise


@router.get("/providers")
def list_ai_providers(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Return configured AI providers without exposing any credentials."""
    return {
        "default_provider": settings.ai_provider,
        "llm_enabled": settings.llm_enabled,
        "openai": {
            "configured": settings.is_openai_configured,
            "model": settings.openai_model,
        },
        "gemini": {
            "configured": settings.is_gemini_configured,
            "model": settings.gemini_model,
        },
    }


def _execute_converse_turn(
    payload: ConverseRequest,
    patient_id: str,
    db: Session,
    settings: Settings,
) -> ConverseResponse:
    started = time.perf_counter()
    conv = ConversationManager(db)
    logger = LoggingService(db)

    # 1. Deterministic Emergency Safety Layer runs BEFORE AI or MCP
    emergency_decision = EmergencySafetyChecker().check_text(payload.message)
    if emergency_decision is not None:
        emergency_reply = (
            f"URGENT SAFETY NOTICE: Your message describes warning signs that require immediate "
            f"emergency medical attention ({emergency_decision.reason}).\n\n"
            f"• Call {settings.emergency_number} immediately.\n"
            f"• Call ambulance {settings.ambulance_number} where appropriate.\n"
            f"• Do not travel alone.\n\n"
            f"This is not a medical diagnosis."
        )
        conv.append_message(patient_id, "user", payload.message)
        conv.append_message(patient_id, "assistant", emergency_reply)
        logger.record(
            patient_id=patient_id,
            route="EMERGENCY",
            priority="EMERGENCY",
            source_used="NONE",
            status="EMERGENCY",
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        return ConverseResponse(
            reply=emergency_reply,
            provider="safety_engine",
            model="deterministic",
            duration_ms=int((time.perf_counter() - started) * 1000),
            emergency=True,
            emergency_contacts={
                "emergency": settings.emergency_number,
                "ambulance": settings.ambulance_number,
            },
        )

    # 2. Load multi-turn history and run selected AI provider with tool-calling loop
    history = conv.get_history(patient_id)
    gateway = PolicyControlledToolGateway(db=db, settings=settings, patient_id=patient_id)
    orchestrator = AgentOrchestrator(settings=settings, gateway=gateway)

    try:
        turn = orchestrator.run(
            history=history,
            user_message=payload.message,
            provider=payload.provider,
            model=payload.model,
        )
    except ProviderUnavailableError as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        db.add(
            AiUsageLog(
                patient_id=patient_id,
                provider=payload.provider or settings.ai_provider,
                model=payload.model or (settings.gemini_model if (payload.provider or settings.ai_provider) == "gemini" else settings.openai_model),
                prompt_tokens=0,
                completion_tokens=0,
                duration_ms=elapsed_ms,
                success=False,
            )
        )
        db.commit()
        logger.record(
            patient_id=patient_id,
            route="AI_CHAT",
            priority="NORMAL",
            source_used="NONE",
            status="FAILED",
            duration_ms=elapsed_ms,
            error_message=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    # 3. Persist conversation turns scoped to this patient_id & record AI usage telemetry
    conv.append_message(patient_id, "user", payload.message)
    conv.append_message(patient_id, "assistant", turn.reply)
    usage = turn.token_usage or {}
    db.add(
        AiUsageLog(
            patient_id=patient_id,
            provider=turn.provider,
            model=turn.model,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            duration_ms=turn.duration_ms,
            success=True,
        )
    )
    db.commit()

    return ConverseResponse(
        reply=turn.reply,
        provider=turn.provider,
        model=turn.model,
        duration_ms=turn.duration_ms,
        emergency=False,
        doctor=turn.doctor,
        doctors=turn.doctors,
        patient_profile_required=turn.patient_profile_required,
        booking_proposal=turn.booking_proposal,
        tools_invoked=turn.tools_invoked,
        token_usage=turn.token_usage,
    )


@router.post("/converse", response_model=ConverseResponse)
def converse_with_agent(
    payload: ConverseRequest,
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ConverseResponse:
    """Multi-turn AI healthcare conversation with policy-controlled tool calling."""
    return _execute_converse_turn(payload, session.patient_id, db, settings)


@router.post("/converse/stream")
def converse_stream(
    payload: ConverseRequest,
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Server-Sent Events endpoint streaming native LLM tokens and final structured metadata."""

    def event_generator():
        started = time.perf_counter()
        conv = ConversationManager(db)
        logger = LoggingService(db)
        patient_id = session.patient_id

        try:
            emergency_decision = EmergencySafetyChecker().check_text(payload.message)
            if emergency_decision is not None:
                emergency_reply = (
                    f"URGENT SAFETY NOTICE: Your message describes warning signs that require immediate "
                    f"emergency medical attention ({emergency_decision.reason}).\n\n"
                    f"• Call {settings.emergency_number} immediately.\n"
                    f"• Call ambulance {settings.ambulance_number} where appropriate.\n"
                    f"• Do not travel alone.\n\n"
                    f"This is not a medical diagnosis."
                )
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                conv.append_message(patient_id, "user", payload.message)
                conv.append_message(patient_id, "assistant", emergency_reply)
                logger.record(
                    patient_id=patient_id,
                    route="EMERGENCY",
                    priority="EMERGENCY",
                    source_used="NONE",
                    status="EMERGENCY",
                    duration_ms=elapsed_ms,
                )
                result = ConverseResponse(
                    reply=emergency_reply,
                    provider="safety_engine",
                    model="deterministic",
                    duration_ms=elapsed_ms,
                    emergency=True,
                    emergency_contacts={
                        "emergency": settings.emergency_number,
                        "ambulance": settings.ambulance_number,
                    },
                )
                yield f"event: delta\ndata: {json.dumps({'text': emergency_reply})}\n\n"
                yield f"event: done\ndata: {result.model_dump_json()}\n\n"
                return

            history = conv.get_history(patient_id)
            gateway = PolicyControlledToolGateway(db=db, settings=settings, patient_id=patient_id)
            orchestrator = AgentOrchestrator(settings=settings, gateway=gateway)

            final_turn = None
            try:
                for kind, data in orchestrator.run_stream(
                    history=history,
                    user_message=payload.message,
                    provider=payload.provider,
                    model=payload.model,
                ):
                    if kind == "delta":
                        yield f"event: delta\ndata: {json.dumps({'text': data})}\n\n"
                    elif kind == "done":
                        final_turn = data
            except ProviderUnavailableError as exc:
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                chosen_prov = payload.provider or settings.ai_provider
                db.add(
                    AiUsageLog(
                        patient_id=patient_id,
                        provider=chosen_prov,
                        model=payload.model or (settings.gemini_model if chosen_prov == "gemini" else settings.openai_model),
                        prompt_tokens=0,
                        completion_tokens=0,
                        duration_ms=elapsed_ms,
                        success=False,
                    )
                )
                db.commit()
                logger.record(
                    patient_id=patient_id,
                    route="AI_CHAT",
                    priority="NORMAL",
                    source_used="NONE",
                    status="FAILED",
                    duration_ms=elapsed_ms,
                    error_message=str(exc),
                )
                yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"
                return

            if final_turn is None:
                yield f"event: error\ndata: {json.dumps({'detail': 'No response produced by AI agent.'})}\n\n"
                return

            conv.append_message(patient_id, "user", payload.message)
            conv.append_message(patient_id, "assistant", final_turn.reply)
            usage = final_turn.token_usage or {}
            db.add(
                AiUsageLog(
                    patient_id=patient_id,
                    provider=final_turn.provider,
                    model=final_turn.model,
                    prompt_tokens=int(usage.get("prompt_tokens", 0)),
                    completion_tokens=int(usage.get("completion_tokens", 0)),
                    duration_ms=final_turn.duration_ms,
                    success=True,
                )
            )
            db.commit()

            result = ConverseResponse(
                reply=final_turn.reply,
                provider=final_turn.provider,
                model=final_turn.model,
                duration_ms=final_turn.duration_ms,
                emergency=False,
                doctor=final_turn.doctor,
                doctors=final_turn.doctors,
                patient_profile_required=final_turn.patient_profile_required,
                booking_proposal=final_turn.booking_proposal,
                tools_invoked=final_turn.tools_invoked,
                token_usage=final_turn.token_usage,
            )
            yield f"event: done\ndata: {result.model_dump_json()}\n\n"
        except HTTPException as exc:
            yield f"event: error\ndata: {json.dumps({'detail': exc.detail})}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'detail': f'Stream error: {type(exc).__name__}'})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/conversations/reset")
def reset_conversation(
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Clear conversation history for the active patient session."""
    deleted = ConversationManager(db).clear_history(session.patient_id)
    return {"reset": True, "deleted_messages": deleted}


@router.post("/appointments/confirm", response_model=AppointmentStatus)
def confirm_appointment_booking(
    payload: ConfirmBookingRequest,
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AppointmentStatus:
    """Explicitly confirm and book a specific doctor slot for the active patient session."""
    adapter = get_hospital_adapter(db, settings)
    candidate = adapter.find_doctor_by_id(payload.doctor_id, payload.doctor_type)
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active doctor {payload.doctor_id} not found.",
        )

    profile = PatientService(db).get_profile(session.patient_id)
    booking = adapter.book_slot(
        patient_id=session.patient_id,
        doctor=candidate,
        doctor_type=payload.doctor_type,
        selected_slot=payload.slot,
        appointment_date=payload.appointment_date,
        patient_name=profile.full_name if profile else None,
        patient_mobile=profile.mobile if profile else None,
        idempotency_key=payload.idempotency_key,
    )
    LoggingService(db).record(
        patient_id=session.patient_id,
        route=payload.doctor_type,
        priority="NORMAL",
        source_used="EXCEL" if payload.doctor_type == "GENERAL" else "DB",
        doctor_id=payload.doctor_id,
        status="SUCCESS" if booking.booked else "FAILED",
        duration_ms=0,
        error_message=None if booking.booked else booking.message,
    )
    return booking


@router.get("/appointments/{appointment_id}/slots")
def get_reschedule_slots(
    appointment_id: int,
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Return unbooked slots for the doctor of an appointment owned by this patient."""
    appt = AppointmentService(db).get_patient_appointment(session.patient_id, appointment_id)
    if appt is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    adapter = get_hospital_adapter(db, settings)
    candidate = adapter.find_doctor_by_id(appt.doctor_id, appt.doctor_type)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Assigned doctor is no longer active.")
    slots = adapter.get_unbooked_slots(candidate)
    return {"appointment_id": appt.id, "doctor_id": appt.doctor_id, "available_slots": slots}


@router.patch("/appointments/{appointment_id}/reschedule", response_model=AppointmentStatus)
def reschedule_appointment(
    appointment_id: int,
    payload: RescheduleBookingRequest,
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AppointmentStatus:
    """Reschedule an existing patient appointment atomically."""
    svc = AppointmentService(db)
    appt = svc.get_patient_appointment(session.patient_id, appointment_id)
    if appt is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    adapter = get_hospital_adapter(db, settings)
    candidate = adapter.find_doctor_by_id(appt.doctor_id, appt.doctor_type)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Assigned doctor is no longer active.")

    outcome = svc.reschedule_appointment(
        patient_id=session.patient_id,
        appointment_id=appointment_id,
        doctor=candidate,
        new_slot=payload.slot,
    )
    LoggingService(db).record(
        patient_id=session.patient_id,
        route=appt.doctor_type,
        priority="NORMAL",
        source_used="EXCEL" if appt.doctor_type == "GENERAL" else "DB",
        doctor_id=appt.doctor_id,
        status="RESCHEDULED" if outcome.booked else "FAILED",
        duration_ms=0,
        error_message=None if outcome.booked else outcome.message,
    )
    return outcome


@router.delete("/appointments/{appointment_id}", response_model=AppointmentCancelResponse)
def cancel_appointment(
    appointment_id: int,
    session: PatientSession = Depends(require_patient_session),
    db: Session = Depends(get_db),
) -> AppointmentCancelResponse:
    """Cancel an appointment owned by the current patient and free the slot."""
    cancelled = AppointmentService(db).cancel_appointment(session.patient_id, appointment_id)
    if cancelled is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    LoggingService(db).record(
        patient_id=session.patient_id,
        route=cancelled.doctor_type,
        priority="NORMAL",
        source_used="EXCEL" if cancelled.doctor_type == "GENERAL" else "DB",
        doctor_id=cancelled.doctor_id,
        status="CANCELLED",
        duration_ms=0,
    )
    return AppointmentCancelResponse(
        cancelled=True,
        appointment_id=appointment_id,
        message=f"Cancelled appointment with {cancelled.doctor_name} ({cancelled.slot}).",
    )


@router.post("/staff/login", response_model=StaffLoginResponse)
def staff_login(
    payload: StaffLoginRequest,
    db: Session = Depends(get_db),
) -> StaffLoginResponse:
    """Authenticate a staff or administrator user and issue a server-side session token."""
    token, user, error_msg = StaffAuthService(db).authenticate(payload.username, payload.password)
    if token is None or user is None:
        code = (
            status.HTTP_429_TOO_MANY_REQUESTS
            if error_msg and "locked" in error_msg.lower()
            else status.HTTP_401_UNAUTHORIZED
        )
        raise HTTPException(status_code=code, detail=error_msg or "Authentication failed.")
    return StaffLoginResponse(
        token=token,
        username=user.username,
        full_name=user.full_name,
        role=user.role if user.role in {"ADMIN", "RECEPTIONIST", "DOCTOR", "STAFF"} else "STAFF",
        must_change_password=bool(user.must_change_password),
        expires_in_seconds=STAFF_SESSION_TTL_SECONDS,
    )


@router.post("/staff/logout")
def staff_logout(
    x_staff_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    """Invalidate the current staff/admin session."""
    candidate = _extract_staff_token(x_staff_token, authorization)
    if not candidate:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Staff token required.")
    return {"logged_out": StaffAuthService(db).logout(candidate)}


@router.get("/staff/me", response_model=StaffUserOut)
def staff_me(
    user: Optional[StaffUser] = Depends(require_staff_role),
) -> StaffUserOut:
    """Return the authenticated staff user profile."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Individual staff login required.",
        )
    return StaffUserOut.model_validate(user)


@router.get("/admin/specialists", response_model=list[SpecialistOut])
def admin_list_specialists(
    specialty: Optional[str] = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> list[SpecialistOut]:
    """Admin-only paginated specialist directory."""
    stmt = select(Specialist)
    if specialty and specialty.strip():
        stmt = stmt.where(func.lower(Specialist.specialty) == specialty.strip().lower())
    stmt = stmt.order_by(Specialist.id.asc()).offset(offset).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return [SpecialistOut.model_validate(r) for r in rows]


@router.post("/admin/specialists", response_model=SpecialistOut)
def admin_create_specialist(
    payload: SpecialistCreate,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> SpecialistOut:
    """Admin-only endpoint to add a new specialist doctor."""
    spec = Specialist(
        name=payload.name.strip(),
        specialty=payload.specialty,
        description=payload.description.strip(),
        available_slots=json.dumps([s.strip() for s in payload.available_slots if s.strip()]),
        active=True,
    )
    db.add(spec)
    db.commit()
    db.refresh(spec)
    return SpecialistOut.model_validate(spec)


@router.patch("/admin/specialists/{specialist_id}/toggle", response_model=SpecialistOut)
def admin_toggle_specialist(
    specialist_id: int,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> SpecialistOut:
    """Admin-only endpoint to activate/deactivate a specialist."""
    spec = db.execute(select(Specialist).where(Specialist.id == specialist_id)).scalars().first()
    if spec is None:
        raise HTTPException(status_code=404, detail="Specialist not found.")
    spec.active = not spec.active
    db.commit()
    db.refresh(spec)
    return SpecialistOut.model_validate(spec)


@router.get("/admin/staff", response_model=list[StaffUserOut])
def admin_list_staff(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> list[StaffUserOut]:
    """Admin-only paginated list of staff & admin accounts."""
    rows = db.execute(
        select(StaffUser).order_by(StaffUser.id.asc()).offset(offset).limit(limit)
    ).scalars().all()
    return [StaffUserOut.model_validate(r) for r in rows]


@router.post("/admin/staff", response_model=StaffUserOut)
def admin_create_staff(
    payload: StaffUserCreate,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> StaffUserOut:
    """Admin-only endpoint to create a STAFF or ADMIN account."""
    try:
        user = StaffAuthService(db).create_user(
            username=payload.username,
            full_name=payload.full_name,
            password=payload.password,
            role=payload.role,
        )
        return StaffUserOut.model_validate(user)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.patch("/admin/staff/{user_id}/toggle", response_model=StaffUserOut)
def admin_toggle_staff(
    user_id: int,
    admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> StaffUserOut:
    """Admin-only endpoint to activate/deactivate a staff user (cannot deactivate self)."""
    if admin.id == user_id:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own account.")
    user = db.execute(select(StaffUser).where(StaffUser.id == user_id)).scalars().first()
    if user is None:
        raise HTTPException(status_code=404, detail="Staff user not found.")
    user.active = not user.active
    db.commit()
    db.refresh(user)
    return StaffUserOut.model_validate(user)


@router.get("/admin/ai-usage", response_model=list[AiUsageOut])
def admin_list_ai_usage(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> list[AiUsageOut]:
    """Admin-only paginated AI token & latency telemetry."""
    rows = db.execute(
        select(AiUsageLog).order_by(AiUsageLog.id.desc()).offset(offset).limit(limit)
    ).scalars().all()
    return [AiUsageOut.model_validate(r) for r in rows]


@router.post("/admin/maintenance/cleanup")
def admin_cleanup_sessions(
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Admin-only maintenance endpoint to purge expired patient sessions."""
    purged = SessionService(db).cleanup_expired_sessions()
    return {"purged_sessions": purged}


@router.post("/admin/retention/run")
def admin_run_retention_purge(
    retention_days: Optional[int] = Query(default=None, ge=1, le=3650),
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, int]:
    """Admin-only endpoint to purge expired sessions and records past retention_days."""
    days = retention_days if retention_days is not None else settings.data_retention_days
    return RetentionService(db).purge_old_records(days)


@router.get("/admin/knowledge", response_model=list[KnowledgeDocOut])
def admin_list_knowledge(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> list[KnowledgeDocOut]:
    """Admin-only paginated list of hospital knowledge base articles."""
    rows = HospitalKnowledgeService(db).list_docs(limit=limit, offset=offset)
    return [KnowledgeDocOut.model_validate(r) for r in rows]


@router.post("/admin/knowledge", response_model=KnowledgeDocOut)
def admin_create_knowledge(
    payload: KnowledgeDocCreate,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> KnowledgeDocOut:
    """Admin-only endpoint to publish a clinician/operations-verified knowledge article."""
    row = HospitalKnowledgeService(db).create_doc(
        title=payload.title,
        category=payload.category,
        content=payload.content,
        verified_by=payload.verified_by,
    )
    return KnowledgeDocOut.model_validate(row)


@router.patch("/admin/knowledge/{doc_id}/toggle", response_model=KnowledgeDocOut)
def admin_toggle_knowledge(
    doc_id: int,
    _admin: StaffUser = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> KnowledgeDocOut:
    """Admin-only endpoint to activate or archive a knowledge article."""
    row = HospitalKnowledgeService(db).toggle_doc(doc_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Knowledge article not found.")
    return KnowledgeDocOut.model_validate(row)


@router.get("/logs", response_model=list[LogEntry])
def list_triage_logs(
    patient_id: Optional[str] = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _staff: None = Depends(require_staff_role),
    db: Session = Depends(get_db),
) -> list[LogEntry]:
    """Staff-only read-only paginated endpoint returning sanitized triage audit logs."""
    logger = LoggingService(db)
    records = logger.get_logs(patient_id=patient_id, limit=limit, offset=offset)
    return [LogEntry.model_validate(record) for record in records]
