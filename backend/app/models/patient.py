"""Patient registration and intake profile ORM model."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class PatientProfile(Base):
    """Stores verified patient registration and pre-booking intake details."""

    __tablename__ = "patients"
    __table_args__ = (
        Index("ix_patients_mobile_active", "mobile", "active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_of_birth: Mapped[str | None] = mapped_column(String(16), nullable=True)  # YYYY-MM-DD
    mobile: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_existing_patient: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    existing_mrn: Mapped[str | None] = mapped_column(String(64), nullable=True)
    guardian_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    guardian_relation: Mapped[str | None] = mapped_column(String(48), nullable=True)
    preferred_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    preferred_time: Mapped[str | None] = mapped_column(String(32), nullable=True)
    preferred_doctor: Mapped[str | None] = mapped_column(String(120), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
