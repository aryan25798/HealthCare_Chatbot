"""Audit logging service for triage outcomes without storing full symptom text."""

from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.triage_log import TriageLog


class LoggingService:
    """Writes and reads sanitized triage audit logs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def record(
        self,
        *,
        patient_id: str,
        route: str,
        priority: str,
        source_used: str,
        status: str,
        duration_ms: int,
        doctor_id: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> TriageLog:
        """Persist a single audit log entry without sensitive symptom text."""
        entry = TriageLog(
            patient_id=patient_id[:64] if patient_id else "UNKNOWN",
            route=route,
            priority=priority,
            source_used=source_used,
            doctor_id=doctor_id,
            status=status,
            duration_ms=max(0, int(duration_ms)),
            error_message=error_message[:500] if error_message else None,
        )
        self.db.add(entry)
        self.db.commit()
        self.db.refresh(entry)
        return entry

    def get_logs(
        self,
        patient_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[TriageLog]:
        """Read-only paginated query of triage logs, optionally filtered by patient_id."""
        stmt = select(TriageLog)
        if patient_id and patient_id.strip():
            stmt = stmt.where(TriageLog.patient_id == patient_id.strip())
        stmt = (
            stmt.order_by(TriageLog.timestamp.desc(), TriageLog.id.desc())
            .offset(max(0, offset))
            .limit(max(1, min(limit, 200)))
        )
        return list(self.db.execute(stmt).scalars().all())
