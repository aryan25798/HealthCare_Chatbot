"""SQLite-backed Specialist doctor data source."""

import json
from typing import Optional
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.specialist import Specialist
from app.schemas.triage import DoctorCandidate


class DbSpecialistSource:
    """Reads specialist records exclusively from the SQLite database."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_specialist_by_specialty(self, specialty: str) -> Optional[DoctorCandidate]:
        """Return the first active specialist matching the requested specialty."""
        if not specialty:
            return None

        normalized = specialty.strip().lower()
        stmt = (
            select(Specialist)
            .where(
                Specialist.active.is_(True),
                func.lower(Specialist.specialty) == normalized,
            )
            .order_by(Specialist.id.asc())
        )
        specialist = self.db.execute(stmt).scalars().first()
        if specialist is None:
            return None

        try:
            slots = json.loads(specialist.available_slots)
            if not isinstance(slots, list):
                slots = []
        except (json.JSONDecodeError, TypeError):
            slots = [s.strip() for s in str(specialist.available_slots).split(",") if s.strip()]

        return DoctorCandidate(
            doctor_id=f"SP{specialist.id:03d}",
            name=specialist.name,
            qualification_or_specialty=specialist.specialty,
            description=specialist.description,
            available_slots=[str(s).strip() for s in slots if str(s).strip()],
            source="DB",
        )
