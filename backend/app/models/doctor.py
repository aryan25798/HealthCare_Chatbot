"""General Physician, Doctor Leave, Holidays, Schedule Settings, and Excel Sync ORM models."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class GeneralPhysician(Base):
    """General Physician directory persisted in DB and synchronized with gp_doctors.xlsx."""

    __tablename__ = "general_physicians"
    __table_args__ = (
        Index("ix_gp_active_branch", "active", "branch"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doctor_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    qualification: Mapped[str] = mapped_column(String(160), nullable=False)
    department: Mapped[str] = mapped_column(String(80), nullable=False, default="General Medicine")
    experience_years: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    contact_info: Mapped[str | None] = mapped_column(String(120), nullable=True)
    branch: Mapped[str] = mapped_column(String(80), nullable=False, default="Main Campus")
    consultation_fee: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    consultation_type: Mapped[str] = mapped_column(String(32), nullable=False, default="In-Person")
    consultation_duration_mins: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    buffer_mins: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    working_days: Mapped[str] = mapped_column(
        String(120), nullable=False, default='["Mon","Tue","Wed","Thu","Fri","Sat"]'
    )
    working_hours: Mapped[str] = mapped_column(
        String(160), nullable=False, default='{"start":"09:00","end":"17:00"}'
    )
    break_timings: Mapped[str] = mapped_column(
        String(160), nullable=False, default='[{"start":"13:00","end":"14:00"}]'
    )
    available_days: Mapped[str] = mapped_column(String(120), nullable=False, default="Mon-Sat")
    slot_times: Mapped[str] = mapped_column(Text, nullable=False, default="09:00 AM, 11:30 AM, 04:00 PM")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    photo_url: Mapped[str | None] = mapped_column(String(256), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sync_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DoctorLeave(Base):
    """Doctor unavailability, leave, or blocked time ranges."""

    __tablename__ = "doctor_leaves"
    __table_args__ = (
        Index("ix_leave_doctor_dates", "doctor_id", "start_date", "end_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doctor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    doctor_type: Mapped[str] = mapped_column(String(32), nullable=False)  # GENERAL | SPECIALIST
    start_date: Mapped[str] = mapped_column(String(16), nullable=False)  # YYYY-MM-DD
    end_date: Mapped[str] = mapped_column(String(16), nullable=False)    # YYYY-MM-DD
    start_time: Mapped[str | None] = mapped_column(String(16), nullable=True)  # HH:MM optional
    end_time: Mapped[str | None] = mapped_column(String(16), nullable=True)    # HH:MM optional
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    leave_type: Mapped[str] = mapped_column(String(32), nullable=False, default="LEAVE")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class HospitalHoliday(Base):
    """Hospital-wide or branch-specific holidays when OPD bookings are closed."""

    __tablename__ = "hospital_holidays"
    __table_args__ = (
        UniqueConstraint("holiday_date", "branch", name="uq_holiday_date_branch"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    holiday_date: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # YYYY-MM-DD
    branch: Mapped[str] = mapped_column(String(80), nullable=False, default="ALL")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ScheduleSettings(Base):
    """Global hospital scheduling policy (30-day advance window, min notice, hold TTL)."""

    __tablename__ = "hospital_schedule_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    max_advance_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    min_notice_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    hold_ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class ExcelSyncLog(Base):
    """Durable synchronization audit trail between DB GeneralPhysicians and gp_doctors.xlsx."""

    __tablename__ = "excel_sync_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)  # SYNC | IMPORT | EXPORT | RECONCILE
    status: Mapped[str] = mapped_column(String(24), nullable=False)     # SUCCESS | FAILED | PARTIAL
    records_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    triggered_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    backup_path: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
