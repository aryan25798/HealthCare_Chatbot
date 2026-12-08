"""Server-side patient session lifecycle and kiosk isolation service."""

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Literal, Optional
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.patient_session import PatientSession


def hash_session_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of a session token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class SessionService:
    """Manages ephemeral kiosk and personal patient sessions."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_session(
        self,
        *,
        mode: Literal["personal", "kiosk"],
        ttl_seconds: int,
    ) -> tuple[str, PatientSession]:
        """Create a new isolated patient session and return (raw_token, session_row)."""
        raw_token = secrets.token_urlsafe(32)
        prefix = "K" if mode == "kiosk" else "P"
        patient_id = f"{prefix}-{secrets.token_hex(3).upper()}"
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=max(30, ttl_seconds))

        row = PatientSession(
            token_hash=hash_session_token(raw_token),
            patient_id=patient_id,
            mode=mode,
            active=True,
            created_at=now,
            last_activity_at=now,
            expires_at=expires,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return raw_token, row

    def validate_session(
        self,
        raw_token: str,
        *,
        refresh_ttl_seconds: Optional[int] = None,
    ) -> Optional[PatientSession]:
        """Validate token, check expiry, and optionally slide expiration window."""
        if not raw_token or not raw_token.strip():
            return None
        digest = hash_session_token(raw_token.strip())
        row = self.db.execute(
            select(PatientSession).where(PatientSession.token_hash == digest)
        ).scalars().first()
        if row is None or not row.active:
            return None

        now = datetime.now(timezone.utc)
        if _as_utc(row.expires_at) <= now:
            row.active = False
            self.db.commit()
            return None

        if refresh_ttl_seconds is not None:
            row.last_activity_at = now
            row.expires_at = now + timedelta(seconds=max(30, refresh_ttl_seconds))
            self.db.commit()
            self.db.refresh(row)
        return row

    def invalidate_session(self, raw_token: str) -> bool:
        """Terminate a session immediately (used by kiosk End Session)."""
        if not raw_token or not raw_token.strip():
            return False
        digest = hash_session_token(raw_token.strip())
        row = self.db.execute(
            select(PatientSession).where(PatientSession.token_hash == digest)
        ).scalars().first()
        if row is None:
            return False
        row.active = False
        self.db.commit()
        return True

    def cleanup_expired_sessions(self) -> int:
        """Purge expired or inactive patient sessions."""
        now = datetime.now(timezone.utc)
        result = self.db.execute(
            delete(PatientSession).where(
                (PatientSession.active.is_(False)) | (PatientSession.expires_at <= now)
            )
        )
        self.db.commit()
        return int(result.rowcount or 0)
