"""SQLAlchemy 2.x database setup for SQLite persistence."""

from collections.abc import Generator
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def _build_engine(database_url: str):
    if database_url.startswith("sqlite:///"):
        db_path = database_url.replace("sqlite:///", "", 1)
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            future=True,
        )
    return create_engine(database_url, future=True)


settings = get_settings()
engine = _build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine=None) -> None:
    """Create all database tables and composite indexes if they do not exist."""
    from sqlalchemy import text
    from app.models import (  # noqa: F401
        ai_usage,
        appointment,
        conversation,
        doctor,
        knowledge,
        notification,
        patient,
        patient_session,
        specialist,
        staff,
        triage_log,
    )

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    index_ddls = [
        "CREATE INDEX IF NOT EXISTS ix_specialists_active_specialty ON specialists (active, specialty)",
        "CREATE INDEX IF NOT EXISTS ix_specialists_active_lower_spec ON specialists (active, lower(specialty), id)",
        "CREATE INDEX IF NOT EXISTS ix_appointments_patient_created ON appointments (patient_id, created_at)",
        "CREATE INDEX IF NOT EXISTS ix_triage_log_patient_ts ON triage_log (patient_id, timestamp)",
        "CREATE INDEX IF NOT EXISTS ix_conversation_patient_id_pk ON conversation_messages (patient_id, id)",
        "CREATE INDEX IF NOT EXISTS ix_patient_sessions_active_expires ON patient_sessions (active, expires_at)",
        "CREATE INDEX IF NOT EXISTS ix_staff_sessions_active_expires ON staff_sessions (active, expires_at)",
        "CREATE INDEX IF NOT EXISTS ix_ai_usage_ts ON ai_usage_log (timestamp)",
    ]
    with eng.begin() as conn:
        for ddl in index_ddls:
            conn.execute(text(ddl))


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
