"""Deterministic local emergency safety override."""

import re
from typing import Optional

from app.schemas.triage import ChatRequest, RouterDecision


_EMERGENCY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(severe\s+chest\s+pain|crushing\s+chest|chest\s+pain|chest\s+tightness|heart\s+attack)\b",
            re.IGNORECASE,
        ),
        "Potential cardiac emergency detected in symptom description.",
    ),
    (
        re.compile(
            r"\b(severe\s+breathlessness|difficulty\s+breathing|shortness\s+of\s+breath|cannot\s+breathe|can't\s+breathe|unable\s+to\s+breathe|gasping|suffocating)\b",
            re.IGNORECASE,
        ),
        "Severe respiratory distress detected in symptom description.",
    ),
    (
        re.compile(
            r"\b(stroke|face\s+drooping|slurred\s+speech|sudden\s+weakness|one[- ]sided\s+weakness|paralysis|sudden\s+loss\s+of\s+vision)\b",
            re.IGNORECASE,
        ),
        "Potential stroke warning signs detected in symptom description.",
    ),
    (
        re.compile(
            r"\b(heavy\s+bleeding|severe\s+bleeding|uncontrolled\s+bleeding|vomiting\s+blood|coughing\s+up\s+blood|hemorrhage)\b",
            re.IGNORECASE,
        ),
        "Severe or uncontrolled bleeding detected in symptom description.",
    ),
    (
        re.compile(
            r"\b(unconscious|unconsciousness|unresponsive|passed\s+out|not\s+waking\s+up|coma)\b",
            re.IGNORECASE,
        ),
        "Loss of consciousness detected in symptom description.",
    ),
    (
        re.compile(
            r"\b(seizure|seizures|convulsion|convulsions)\b",
            re.IGNORECASE,
        ),
        "Seizure activity detected in symptom description.",
    ),
]


class EmergencySafetyChecker:
    """Runs deterministic safety checks before any AI or general routing."""

    def check_text(self, text: str) -> Optional[RouterDecision]:
        """Return an EMERGENCY RouterDecision if red-flag symptoms are present in raw text."""
        cleaned = (text or "").strip()
        for pattern, reason in _EMERGENCY_PATTERNS:
            if pattern.search(cleaned):
                return RouterDecision(
                    priority="EMERGENCY",
                    route="EMERGENCY",
                    specialty=None,
                    reason=reason,
                )
        return None

    def check(self, request: ChatRequest) -> Optional[RouterDecision]:
        """Return an EMERGENCY RouterDecision if red-flag symptoms are present."""
        return self.check_text(request.problem)
