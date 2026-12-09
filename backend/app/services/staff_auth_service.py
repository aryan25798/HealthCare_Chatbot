"""Staff and Administrator authentication service using Argon2id (with PBKDF2 legacy verify)."""

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Literal, Optional
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.staff import StaffSession, StaffUser
from app.services.session_service import _as_utc, hash_session_token

PBKDF2_ITERATIONS = 310_000
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
STAFF_SESSION_TTL_SECONDS = 8 * 3600

_ARGON2 = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)
StaffRole = Literal["ADMIN", "RECEPTIONIST", "DOCTOR", "STAFF"]


def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    return _ARGON2.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against an Argon2id or legacy PBKDF2-HMAC-SHA256 digest."""
    if not stored_hash:
        return False
    if stored_hash.startswith("$argon2"):
        try:
            return _ARGON2.verify(stored_hash, password)
        except (VerifyMismatchError, Exception):
            return False
    try:
        scheme, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            int(iter_str),
        )
        return secrets.compare_digest(dk.hex(), expected_hex)
    except (ValueError, TypeError):
        return False


class StaffAuthService:
    """Manages Staff/Admin user accounts, login lockout, password rotation, and session lifecycle."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_user(
        self,
        *,
        username: str,
        full_name: str,
        password: str,
        role: StaffRole = "STAFF",
        must_change_password: bool = False,
    ) -> StaffUser:
        """Create a new staff or admin user with Argon2id hashed credentials."""
        clean_user = username.strip().lower()
        existing = self.db.execute(
            select(StaffUser).where(StaffUser.username == clean_user)
        ).scalars().first()
        if existing is not None:
            raise ValueError(f"Username '{clean_user}' already exists.")

        user = StaffUser(
            username=clean_user,
            full_name=full_name.strip(),
            role=role,
            password_hash=hash_password(password),
            active=True,
            must_change_password=must_change_password,
            password_updated_at=datetime.now(timezone.utc),
        )
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def authenticate(
        self, username: str, password: str
    ) -> tuple[Optional[str], Optional[StaffUser], Optional[str]]:
        """Authenticate staff user. Returns (raw_token, user, error_reason)."""
        clean_user = (username or "").strip().lower()
        user = self.db.execute(
            select(StaffUser).where(StaffUser.username == clean_user)
        ).scalars().first()
        if user is None or not user.active:
            return None, None, "Invalid username or password."

        now = datetime.now(timezone.utc)
        if user.locked_until is not None and _as_utc(user.locked_until) > now:
            return None, None, "Account temporarily locked due to repeated failed attempts."

        if not verify_password(password, user.password_hash):
            user.failed_attempts += 1
            if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            self.db.commit()
            return None, None, "Invalid username or password."

        # Re-hash legacy PBKDF2 passwords to Argon2id transparently on valid login
        if not user.password_hash.startswith("$argon2"):
            user.password_hash = hash_password(password)

        user.failed_attempts = 0
        user.locked_until = None
        raw_token = secrets.token_urlsafe(32)
        session = StaffSession(
            token_hash=hash_session_token(raw_token),
            staff_user_id=user.id,
            role=user.role,
            active=True,
            created_at=now,
            expires_at=now + timedelta(seconds=STAFF_SESSION_TTL_SECONDS),
        )
        self.db.add(session)
        self.db.commit()
        self.db.refresh(user)
        return raw_token, user, None

    def change_password(self, user: StaffUser, current_password: str, new_password: str) -> None:
        """Verify current password, enforce strong new password, and rotate credentials."""
        if not verify_password(current_password, user.password_hash):
            raise ValueError("Current password is incorrect.")
        if len(new_password.strip()) < 8 or new_password.strip() == current_password.strip():
            raise ValueError("New password must be at least 8 characters and different from current.")
        user.password_hash = hash_password(new_password.strip())
        user.must_change_password = False
        user.password_updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(user)

    def revoke_all_sessions(self, user_id: int) -> int:
        """Invalidate all active sessions for a staff user."""
        res = self.db.execute(
            update(StaffSession)
            .where(StaffSession.staff_user_id == user_id, StaffSession.active.is_(True))
            .values(active=False)
        )
        self.db.commit()
        return int(res.rowcount or 0)

    def validate_session(self, raw_token: str) -> Optional[StaffUser]:
        """Validate a staff bearer/header token and return the active StaffUser."""
        if not raw_token or not raw_token.strip():
            return None
        digest = hash_session_token(raw_token.strip())
        sess = self.db.execute(
            select(StaffSession).where(StaffSession.token_hash == digest)
        ).scalars().first()
        if sess is None or not sess.active:
            return None
        now = datetime.now(timezone.utc)
        if _as_utc(sess.expires_at) <= now:
            sess.active = False
            self.db.commit()
            return None

        user = self.db.execute(
            select(StaffUser).where(StaffUser.id == sess.staff_user_id, StaffUser.active.is_(True))
        ).scalars().first()
        return user

    def logout(self, raw_token: str) -> bool:
        """Invalidate a staff session token immediately."""
        if not raw_token or not raw_token.strip():
            return False
        digest = hash_session_token(raw_token.strip())
        sess = self.db.execute(
            select(StaffSession).where(StaffSession.token_hash == digest)
        ).scalars().first()
        if sess is None:
            return False
        sess.active = False
        self.db.commit()
        return True
