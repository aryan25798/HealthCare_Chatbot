"""Deterministic, clinician-verified Hospital Knowledge Base retrieval (RAG) service."""

import math
import re
from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import HospitalKnowledgeDoc

_STOPWORDS = {
    "the", "is", "at", "which", "on", "a", "an", "and", "or", "for", "to", "of",
    "in", "with", "what", "how", "when", "where", "do", "does", "i", "my", "me",
    "can", "you", "about", "are", "please", "tell", "need", "before", "after",
}

DEFAULT_KNOWLEDGE_DOCS: list[dict[str, str]] = [
    {
        "title": "Outpatient (OPD) & 24/7 Emergency Department Hours",
        "category": "departments",
        "content": (
            "Outpatient (OPD) consultations run Monday to Saturday, 08:30 AM to 06:00 PM "
            "across General Medicine, Cardiology, Dermatology, Orthopedics, Neurology, ENT, "
            "Gastroenterology, and Pediatrics. The Emergency & Trauma Department operates 24/7 "
            "including Sundays and public holidays. For immediate emergencies, call 112 or ambulance 108."
        ),
        "verified_by": "Hospital Operations (Default)",
    },
    {
        "title": "Diagnostic Lab Fasting & Ultrasound Preparation",
        "category": "preparation",
        "content": (
            "Lipid profile, fasting blood sugar (FBS), and liver/renal fasting panels require "
            "10 to 12 hours of overnight fasting (plain water is permitted; avoid tea, coffee, "
            "and juice). Whole-abdomen ultrasound requires 6 hours of fasting and a full bladder "
            "(drink 3-4 glasses of water 45 minutes before the scan). Sample collection opens at 07:00 AM."
        ),
        "verified_by": "Pathology & Radiology Dept (Default)",
    },
    {
        "title": "Cashless Health Insurance & TPA Desk",
        "category": "insurance",
        "content": (
            "The Insurance & TPA Helpdesk is located on the Ground Floor (Main Lobby, Counter 4) "
            "and operates Monday to Saturday, 09:00 AM to 05:30 PM. For planned admissions or day-care "
            "procedures, carry a valid government photo ID, active health insurance policy card, "
            "and doctor's admission advice at least 48 hours in advance for pre-authorization."
        ),
        "verified_by": "Billing & TPA Desk (Default)",
    },
    {
        "title": "Inpatient Visiting Hours & Attendant Policy",
        "category": "visiting",
        "content": (
            "General ward visiting hours are 11:00 AM to 12:30 PM and 05:00 PM to 07:00 PM daily. "
            "ICU visiting is restricted to 15 minutes at 11:30 AM and 05:30 PM for one immediate "
            "family member at a time. Children under 12 are discouraged from ICU visits for infection control."
        ),
        "verified_by": "Infection Control & Nursing (Default)",
    },
    {
        "title": "OPD Appointment Check-In & Required Documents",
        "category": "general",
        "content": (
            "Please arrive 15 minutes before your booked appointment slot and check in at the "
            "Outpatient Registration Desk with a valid photo ID, previous prescriptions, lab reports, "
            "and your current medication list. Unclaimed slots may be released after 20 minutes."
        ),
        "verified_by": "Patient Services (Default)",
    },
    {
        "title": "Pharmacy, ECG & Radiology Walk-In Timings",
        "category": "diagnostics",
        "content": (
            "The 24/7 Hospital Pharmacy is located near the Emergency entrance. Routine X-ray, ECG, "
            "and CT scans run 07:30 AM to 08:00 PM Monday to Saturday, with 24/7 emergency imaging "
            "for urgent cases. Digital reports are issued within 4 to 6 hours for routine tests."
        ),
        "verified_by": "Diagnostics Administration (Default)",
    },
]


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


class HospitalKnowledgeService:
    """Manages and retrieves clinician/operations-verified hospital knowledge."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def seed_defaults(self) -> int:
        """Seed baseline hospital policy documents if the table is empty."""
        existing = self.db.execute(select(HospitalKnowledgeDoc.id).limit(1)).first()
        if existing is not None:
            return 0
        for item in DEFAULT_KNOWLEDGE_DOCS:
            self.db.add(HospitalKnowledgeDoc(**item, active=True))
        self.db.commit()
        return len(DEFAULT_KNOWLEDGE_DOCS)

    def search(
        self,
        query: str,
        category: Optional[str] = None,
        top_k: int = 3,
    ) -> list[dict[str, object]]:
        """Retrieve top-k verified knowledge docs scored by BM25-style term relevance."""
        stmt = select(HospitalKnowledgeDoc).where(HospitalKnowledgeDoc.active.is_(True))
        if category and category.strip():
            stmt = stmt.where(HospitalKnowledgeDoc.category == category.strip().lower())
        docs = list(self.db.execute(stmt).scalars().all())
        if not docs:
            return []

        q_tokens = _tokenize(query)
        if not q_tokens:
            return [
                {
                    "id": d.id,
                    "title": d.title,
                    "category": d.category,
                    "content": d.content,
                    "verified_by": d.verified_by,
                }
                for d in docs[:top_k]
            ]

        # Compute IDF across active docs
        n_docs = len(docs)
        doc_tokens_list = [_tokenize(f"{d.title} {d.category} {d.content}") for d in docs]
        df: dict[str, int] = {}
        for d_tokens in doc_tokens_list:
            for tok in set(d_tokens):
                df[tok] = df.get(tok, 0) + 1

        q_lower = (query or "").lower().strip()
        scored: list[tuple[float, HospitalKnowledgeDoc]] = []
        for doc, d_tokens in zip(docs, doc_tokens_list):
            if not d_tokens:
                continue
            tf_map: dict[str, int] = {}
            for tok in d_tokens:
                tf_map[tok] = tf_map.get(tok, 0) + 1
            title_lower = doc.title.lower()
            score = 0.0
            for q_tok in set(q_tokens):
                freq = tf_map.get(q_tok, 0)
                if freq > 0:
                    idf = math.log((n_docs + 1) / (df.get(q_tok, 0) + 1)) + 1.0
                    score += (1.0 + math.log(freq)) * idf
                if q_tok in title_lower:
                    score += 1.5
            if q_lower and q_lower in f"{title_lower} {doc.content.lower()}":
                score += 2.0
            if score > 0:
                scored.append((score, doc))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            {
                "id": d.id,
                "title": d.title,
                "category": d.category,
                "content": d.content,
                "verified_by": d.verified_by,
            }
            for _, d in scored[: max(1, min(top_k, 5))]
        ]

    def list_docs(self, limit: int = 50, offset: int = 0) -> list[HospitalKnowledgeDoc]:
        stmt = (
            select(HospitalKnowledgeDoc)
            .order_by(HospitalKnowledgeDoc.id.asc())
            .offset(max(0, offset))
            .limit(max(1, min(limit, 200)))
        )
        return list(self.db.execute(stmt).scalars().all())

    def create_doc(
        self,
        *,
        title: str,
        category: str,
        content: str,
        verified_by: str,
    ) -> HospitalKnowledgeDoc:
        row = HospitalKnowledgeDoc(
            title=title.strip(),
            category=category.strip().lower(),
            content=content.strip(),
            verified_by=verified_by.strip(),
            active=True,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def toggle_doc(self, doc_id: int) -> Optional[HospitalKnowledgeDoc]:
        row = self.db.execute(
            select(HospitalKnowledgeDoc).where(HospitalKnowledgeDoc.id == doc_id)
        ).scalars().first()
        if row is None:
            return None
        row.active = not row.active
        self.db.commit()
        self.db.refresh(row)
        return row
