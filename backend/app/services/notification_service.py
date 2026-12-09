"""Honest notification delivery tracking service (in-app + optional external providers)."""

from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.notification import NotificationRecord


class NotificationService:
    """Records and delivers patient notifications without fabricating external delivery."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def dispatch(
        self,
        *,
        patient_id: str,
        appointment_id: Optional[int],
        event_type: str,
        title: str,
        message: str,
        channels: tuple[str, ...] = ("IN_APP",),
    ) -> list[NotificationRecord]:
        created: list[NotificationRecord] = []
        for ch in channels:
            upper_ch = ch.upper()
            if upper_ch == "IN_APP":
                status = "DELIVERED"
                detail = "Stored in patient portal inbox."
            else:
                # External SMS/Email gateways are not configured by default; report honestly.
                status = "NOT_CONFIGURED"
                detail = f"{upper_ch} gateway not configured on server."
            rec = NotificationRecord(
                patient_id=patient_id,
                appointment_id=appointment_id,
                channel=upper_ch,
                event_type=event_type,
                title=title[:160],
                message=message,
                delivery_status=status,
                provider_response=detail,
            )
            self.db.add(rec)
            created.append(rec)
        self.db.commit()
        for r in created:
            self.db.refresh(r)
        return created

    def list_patient_notifications(self, patient_id: str, limit: int = 30) -> list[NotificationRecord]:
        stmt = (
            select(NotificationRecord)
            .where(NotificationRecord.patient_id == patient_id)
            .order_by(NotificationRecord.id.desc())
            .limit(max(1, min(limit, 100)))
        )
        return list(self.db.execute(stmt).scalars().all())
