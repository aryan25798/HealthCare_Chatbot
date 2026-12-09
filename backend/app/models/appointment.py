"""Appointment & temporary SlotHold ORM models with atomic double-booking protection."""

from datetime import datetime, timezone
from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class Appointment(Base):
    """Stores patient appointments across full hospital lifecycle (PENDING..COMPLETED)."""

    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("booking_ref", name="uq_appointments_booking_ref"),
        UniqueConstraint("active_slot_key", name="uq_appointments_active_slot_key"),
        UniqueConstraint("idempotency_key", name="uq_appointments_idempotency_key"),
        Index("ix_appointments_patient_created", "patient_id", "created_at"),
        Index("ix_appointments_date_status", "appointment_date", "status"),
        Index("ix_appointments_doctor_date", "doctor_id", "appointment_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_ref: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    patient_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    patient_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    patient_mobile: Mapped[str | None] = mapped_column(String(24), nullable=True)
    doctor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    doctor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    doctor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    department: Mapped[str] = mapped_column(String(80), nullable=False, default="General Medicine", server_default="General Medicine")
    branch: Mapped[str] = mapped_column(String(80), nullable=False, default="Main Campus", server_default="Main Campus")
    consultation_type: Mapped[str] = mapped_column(String(32), nullable=False, default="In-Person", server_default="In-Person")
    consultation_fee: Mapped[int] = mapped_column(Integer, nullable=False, default=500, server_default="500")
    appointment_date: Mapped[str] = mapped_column(String(16), nullable=False, default="", server_default="")
    slot: Mapped[str] = mapped_column(String(64), nullable=False)
    active_slot_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="CONFIRMED", server_default="CONFIRMED"
    )  # PENDING | CONFIRMED | CANCELLED | RESCHEDULED | COMPLETED | NO_SHOW
    booking_source: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PATIENT_WEB", server_default="PATIENT_WEB"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=True,
    )


class SlotHold(Base):
    """Temporary time-limited slot reservation before patient clicks Confirm."""

    __tablename__ = "slot_holds"
    __table_args__ = (
        UniqueConstraint("doctor_id", "appointment_date", "slot", name="uq_slot_hold_doctor_date_slot"),
        Index("ix_slot_holds_expires", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doctor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    appointment_date: Mapped[str] = mapped_column(String(16), nullable=False)
    slot: Mapped[str] = mapped_column(String(64), nullable=False)
    patient_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    hold_token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
