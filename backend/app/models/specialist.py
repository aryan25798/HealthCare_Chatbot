"""Specialist doctor ORM model."""

from sqlalchemy import Boolean, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class Specialist(Base):
    """Represents a specialist doctor stored in SQLite."""

    __tablename__ = "specialists"
    __table_args__ = (
        Index("ix_specialists_active_specialty", "active", "specialty"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    specialty: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    qualification: Mapped[str] = mapped_column(String(160), nullable=False, default="MD / MS Specialist", server_default="MD / MS Specialist")
    department: Mapped[str] = mapped_column(String(80), nullable=False, default="Specialty OPD", server_default="Specialty OPD")
    experience_years: Mapped[int] = mapped_column(Integer, nullable=False, default=8, server_default="8")
    branch: Mapped[str] = mapped_column(String(80), nullable=False, default="Main Campus", server_default="Main Campus")
    consultation_fee: Mapped[int] = mapped_column(Integer, nullable=False, default=800, server_default="800")
    consultation_type: Mapped[str] = mapped_column(String(32), nullable=False, default="In-Person", server_default="In-Person")
    consultation_duration_mins: Mapped[int] = mapped_column(Integer, nullable=False, default=20, server_default="20")
    buffer_mins: Mapped[int] = mapped_column(Integer, nullable=False, default=5, server_default="5")
    working_days: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        default='["Mon","Tue","Wed","Thu","Fri","Sat"]',
        server_default='["Mon","Tue","Wed","Thu","Fri","Sat"]',
    )
    working_hours: Mapped[str] = mapped_column(
        String(160),
        nullable=False,
        default='{"start":"09:00","end":"17:00"}',
        server_default='{"start":"09:00","end":"17:00"}',
    )
    break_timings: Mapped[str] = mapped_column(
        String(160),
        nullable=False,
        default='[{"start":"13:00","end":"14:00"}]',
        server_default='[{"start":"13:00","end":"14:00"}]',
    )
    photo_url: Mapped[str | None] = mapped_column(String(256), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    available_slots: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
