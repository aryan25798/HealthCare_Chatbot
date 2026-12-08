"""Automated data retention and expired-record purge service."""

from datetime import datetime, timedelta, timezone
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.ai_usage import AiUsageLog
from app.models.conversation import ConversationMessage
from app.models.patient_session import PatientSession
from app.models.staff import StaffSession
from app.models.triage_log import TriageLog


class RetentionService:
    """Purges expired sessions and stale operational records past retention_days."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def purge_old_records(self, retention_days: int = 90) -> dict[str, int]:
        """Delete expired sessions and records older than retention_days."""
        safe_days = max(1, retention_days)
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=safe_days)

        res_patient_sessions = self.db.execute(
            delete(PatientSession).where(PatientSession.expires_at <= now)
        )
        res_staff_sessions = self.db.execute(
            delete(StaffSession).where(StaffSession.expires_at <= now)
        )
        res_messages = self.db.execute(
            delete(ConversationMessage).where(ConversationMessage.created_at < cutoff)
        )
        res_ai_usage = self.db.execute(
            delete(AiUsageLog).where(AiUsageLog.timestamp < cutoff)
        )
        res_triage_logs = self.db.execute(
            delete(TriageLog).where(TriageLog.timestamp < cutoff)
        )
        self.db.commit()

        return {
            "patient_sessions_deleted": int(res_patient_sessions.rowcount or 0),
            "staff_sessions_deleted": int(res_staff_sessions.rowcount or 0),
            "conversation_messages_deleted": int(res_messages.rowcount or 0),
            "ai_usage_logs_deleted": int(res_ai_usage.rowcount or 0),
            "triage_logs_deleted": int(res_triage_logs.rowcount or 0),
        }
