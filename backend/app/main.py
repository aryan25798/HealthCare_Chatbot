"""FastAPI application entry point with security headers, rate limiting, and readiness checks."""

from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
import time
import uuid
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.hospital_routes import hospital_router
from app.api.routes import router as api_router
from app.config import get_settings
from app.database.session import SessionLocal, init_db
from app.services.gp_sync_service import seed_general_physicians_from_excel
from app.services.knowledge_service import HospitalKnowledgeService
from app.services.logging_service import LoggingService
from app.services.retention_service import RetentionService
from app.services.scheduling_service import get_schedule_settings, release_expired_holds
from app.services.session_service import SessionService
from app.sources.excel_gp_source import ensure_sample_gp_excel
from scripts.seed_specialists import seed_specialists


MAX_REQUEST_BYTES = 32 * 1024  # 32 KB limit


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema, sample GP Excel, and seed specialists on startup."""
    settings = get_settings()
    init_db()
    ensure_sample_gp_excel(Path(settings.gp_excel_path))
    with SessionLocal() as db:
        seed_specialists(db)
        seed_general_physicians_from_excel(db, settings.gp_excel_path)
        HospitalKnowledgeService(db).seed_defaults()
        get_schedule_settings(db)
        release_expired_holds(db)
        SessionService(db).cleanup_expired_sessions()
        RetentionService(db).purge_old_records(settings.data_retention_days)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title="CareRoute Triage API",
        version="2.0.0",
        description="Patient-facing healthcare triage API with strict one-source-only doctor routing.",
        lifespan=lifespan,
    )

    rate_buckets: dict[str, deque[float]] = defaultdict(deque)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "X-Patient-Session",
            "X-Staff-Token",
            "X-Request-ID",
        ],
    )

    @app.middleware("http")
    async def security_and_rate_limit_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())

        # Enforce request body size limit on POST (skip 5 MB Excel import endpoint)
        if request.method == "POST" and request.url.path != "/api/admin/gps/import":
            content_length = request.headers.get("content-length")
            if content_length and content_length.isdigit() and int(content_length) > MAX_REQUEST_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Request payload exceeds 32 KB limit."},
                    headers={"X-Request-ID": request_id},
                )

        # Sliding-window rate limit on triage, session, and staff login endpoints
        if settings.rate_limit_per_minute > 0 and request.url.path in {
            "/api/chat",
            "/api/sessions",
            "/api/staff/login",
            "/api/converse",
            "/api/converse/stream",
        }:
            client_ip = request.client.host if request.client else "unknown"
            now = time.monotonic()
            bucket = rate_buckets[client_ip]
            while bucket and (now - bucket[0]) > 60.0:
                bucket.popleft()
            if len(bucket) >= settings.rate_limit_per_minute:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests. Please wait a moment and try again."},
                    headers={"X-Request-ID": request_id, "Retry-After": "60"},
                )
            bucket.append(now)

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        """Log validation failures without storing full symptom text."""
        patient_id = "UNKNOWN"
        try:
            body = await request.json()
            if isinstance(body, dict) and isinstance(body.get("patient_id"), str):
                candidate = body["patient_id"].strip()
                if candidate:
                    patient_id = candidate[:64]
        except Exception:
            pass

        invalid_fields = [
            ".".join(str(part) for part in err.get("loc", []))
            for err in exc.errors()
        ]
        try:
            with SessionLocal() as db:
                LoggingService(db).record(
                    patient_id=patient_id,
                    route="NONE",
                    priority="NORMAL",
                    source_used="NONE",
                    doctor_id=None,
                    status="FAILED",
                    duration_ms=0,
                    error_message=f"Validation error on fields: {', '.join(invalid_fields)}",
                )
        except Exception:
            pass

        return JSONResponse(
            status_code=422,
            content={"detail": exc.errors()},
        )

    app.include_router(api_router)
    app.include_router(hospital_router)

    @app.get("/health")
    def health_check() -> dict[str, object]:
        return {
            "status": "ok",
            "app_env": settings.app_env,
            "llm_enabled": settings.is_any_llm_configured,
            "emergency_number": settings.emergency_number,
            "ambulance_number": settings.ambulance_number,
            "kiosk_idle_timeout_seconds": settings.kiosk_idle_timeout_seconds,
        }

    @app.get("/ready")
    def readiness_check() -> JSONResponse:
        db_ok = False
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
                db_ok = True
        except Exception:
            db_ok = False

        excel_ok = Path(settings.gp_excel_path).exists()
        ready = db_ok and excel_ok
        return JSONResponse(
            status_code=200 if ready else 503,
            content={
                "ready": ready,
                "database": "ok" if db_ok else "unavailable",
                "gp_excel": "ok" if excel_ok else "missing",
            },
        )

    return app


app = create_app()
