"""Patient registration, intake validation, and staff patient-search service."""

import re
from typing import Optional
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.patient import PatientProfile


def validate_patient_intake(
    *,
    full_name: str,
    age: Optional[int],
    date_of_birth: Optional[str],
    mobile: str,
    guardian_name: Optional[str],
) -> Optional[str]:
    """Validate mandatory hospital intake fields and minor guardian requirement."""
    if not full_name or len(full_name.strip()) < 2:
        return "Full name (at least 2 characters) is required."
    digits = re.sub(r"\D", "", mobile or "")
    if len(digits) < 10 or len(digits) > 15:
        return "A valid 10-to-15 digit mobile number is required."
    if age is None and not (date_of_birth and date_of_birth.strip()):
        return "Either age or date of birth is required."
    if age is not None and (age < 0 or age > 120):
        return "Age must be between 0 and 120."
    if age is not None and age < 18 and not (guardian_name and len(guardian_name.strip()) >= 2):
        return "Parent or guardian full name is required for patients under 18."
    return None


class PatientService:
    """Manages patient intake profiles scoped per patient_id."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_profile(self, patient_id: str) -> Optional[PatientProfile]:
        return self.db.execute(
            select(PatientProfile).where(PatientProfile.patient_id == patient_id)
        ).scalars().first()

    def upsert_profile(self, patient_id: str, **fields) -> PatientProfile:
        err = validate_patient_intake(
            full_name=fields.get("full_name", ""),
            age=fields.get("age"),
            date_of_birth=fields.get("date_of_birth"),
            mobile=fields.get("mobile", ""),
            guardian_name=fields.get("guardian_name"),
        )
        if err:
            raise ValueError(err)

        row = self.get_profile(patient_id)
        if row is None:
            row = PatientProfile(patient_id=patient_id, **fields)
            self.db.add(row)
        else:
            for k, v in fields.items():
                setattr(row, k, v)
        self.db.commit()
        self.db.refresh(row)
        return row

    def list_patients(
        self, query: Optional[str] = None, limit: int = 50, offset: int = 0
    ) -> list[PatientProfile]:
        stmt = select(PatientProfile)
        if query and query.strip():
            q = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    PatientProfile.patient_id.ilike(q),
                    PatientProfile.full_name.ilike(q),
                    PatientProfile.mobile.ilike(q),
                )
            )
        stmt = stmt.order_by(PatientProfile.id.desc()).offset(max(0, offset)).limit(max(1, min(limit, 200)))
        return list(self.db.execute(stmt).scalars().all())
