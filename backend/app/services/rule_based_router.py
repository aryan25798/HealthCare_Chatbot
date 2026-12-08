"""Offline-capable deterministic rule-based triage router."""

import re

from app.schemas.triage import ChatRequest, RouterDecision, SpecialtyType
from app.services.emergency_checker import EmergencySafetyChecker
from app.services.router_service import RouterService


_SPECIALTY_RULES: list[tuple[SpecialtyType, re.Pattern[str], str]] = [
    (
        "cardiology",
        re.compile(
            r"\b(palpitations?|irregular\s+heartbeat|racing\s+heart|high\s+blood\s+pressure|hypertension|cardiac|angina|chest\s+discomfort)\b",
            re.IGNORECASE,
        ),
        "Cardiac-related symptoms or cardiovascular history indicate cardiology evaluation.",
    ),
    (
        "neurology",
        re.compile(
            r"\b(migraine|chronic\s+headache|severe\s+headache|vertigo|dizziness|numbness|tingling|neuropathy|tremor|nerve\s+pain)\b",
            re.IGNORECASE,
        ),
        "Neurological symptoms indicate neurology specialist evaluation.",
    ),
    (
        "orthopedics",
        re.compile(
            r"\b(joint\s+pain|knee\s+pain|back\s+pain|shoulder\s+pain|fracture|sprain|arthritis|bone\s+pain|sciatica|swollen\s+joint|muscle\s+tear)\b",
            re.IGNORECASE,
        ),
        "Musculoskeletal or joint symptoms indicate orthopedics evaluation.",
    ),
    (
        "dermatology",
        re.compile(
            r"\b(skin\s+rash|rash|eczema|psoriasis|hives|acne|dermatitis|fungal\s+infection|skin\s+lesion|itchy\s+skin|itching\s+skin)\b",
            re.IGNORECASE,
        ),
        "Dermatological symptoms indicate dermatology evaluation.",
    ),
    (
        "ENT",
        re.compile(
            r"\b(ear\s+pain|earache|hearing\s+loss|tinnitus|sinusitis|sinus\s+pain|tonsillitis|hoarseness|ear\s+discharge|nasal\s+blockage)\b",
            re.IGNORECASE,
        ),
        "Ear, nose, or throat symptoms indicate ENT evaluation.",
    ),
    (
        "gastroenterology",
        re.compile(
            r"\b(acid\s+reflux|heartburn|gastritis|abdominal\s+pain|stomach\s+pain|bloating|chronic\s+diarrhea|ulcer|indigestion|jaundice|blood\s+in\s+stool)\b",
            re.IGNORECASE,
        ),
        "Gastrointestinal symptoms indicate gastroenterology evaluation.",
    ),
]


_MEDICAL_HINT_PATTERN = re.compile(
    r"\b(pain|ache|fever|cough|cold|rash|dizz|vertigo|vomit|nausea|bleed|hurt|sore|swell|itch|burn|"
    r"breath|heart|chest|head|stomach|abdom|ear|eye|throat|sinus|skin|knee|back|joint|bone|arm|leg|"
    r"foot|feet|neck|shoulder|doctor|checkup|sick|ill|unwell|tired|fatigue|weak|energy|infect|"
    r"allerg|diabet|hypertension|bp|pressure|migraine|reflux|gastr|diarrh|constipat|ulcer|child|"
    r"baby|toddler|medicin|tablet|symptom|health|clinic|hospital|fracture|sprain|numb|tingl|"
    r"tremor|tinnitus|hearing|eczema|psoriasis|hive|acne|palpitation|angina|seizure|stroke|"
    r"unconscious|appetite|sneez|runny\s+nose|phlegm|chills)\b",
    re.IGNORECASE,
)

_NON_MEDICAL_PATTERN = re.compile(
    r"^(hi|hello|hey|good\s+(morning|afternoon|evening)|thanks|thank\s+you|ok|okay)[!.\s]*$|"
    r"\b(weather|forecast|joke|poem|story|capital\s+of|president|prime\s+minister|cricket|"
    r"football\s+score|movie|song|recipe|python|javascript|code|program|homework|math|"
    r"calculate|translate|stock\s+price|bitcoin|crypto)\b",
    re.IGNORECASE,
)


def is_non_medical_query(text: str) -> bool:
    """Return True only when text has no medical hints and matches greeting/off-topic patterns."""
    cleaned = text.strip()
    if _MEDICAL_HINT_PATTERN.search(cleaned):
        return False
    return bool(_NON_MEDICAL_PATTERN.search(cleaned))


class RuleBasedRouter(RouterService):
    """Deterministic triage router used offline and as a safe fallback."""

    def __init__(self, emergency_checker: EmergencySafetyChecker | None = None) -> None:
        self.emergency_checker = emergency_checker or EmergencySafetyChecker()

    def decide(self, request: ChatRequest) -> RouterDecision:
        emergency = self.emergency_checker.check(request)
        if emergency is not None:
            return emergency

        text = request.problem.strip()
        if is_non_medical_query(text):
            return RouterDecision(
                priority="NORMAL",
                route="GENERAL",
                specialty=None,
                reason="Non-medical or greeting query; prompting user for health symptoms.",
                is_medical=False,
            )
        diseases_text = " ".join(request.other_diseases).lower()
        is_long_duration = request.days_suffering > 14
        has_chronic_history = len(request.other_diseases) > 0

        # Pediatric rule: children under 12 are routed to pediatrics
        if request.age < 12:
            priority = "HIGH" if (request.days_suffering >= 5 or has_chronic_history) else "NORMAL"
            return RouterDecision(
                priority=priority,
                route="SPECIALIST",
                specialty="pediatrics",
                reason="Patient age is under 12; routing to pediatrics specialist.",
            )

        # Match clear specialist symptom patterns
        for specialty, pattern, reason in _SPECIALTY_RULES:
            if pattern.search(text):
                priority = "HIGH" if (is_long_duration or has_chronic_history) else "NORMAL"
                return RouterDecision(
                    priority=priority,
                    route="SPECIALIST",
                    specialty=specialty,
                    reason=reason,
                )

        # Context-aware chronic condition escalation when duration > 14 days
        if is_long_duration:
            if "diabetes" in diseases_text and re.search(r"\b(foot|tingling|numb|vision|headache)\b", text, re.IGNORECASE):
                return RouterDecision(
                    priority="HIGH",
                    route="SPECIALIST",
                    specialty="neurology",
                    reason="Long-duration symptoms with diabetes history warrant neurology evaluation.",
                )
            if "hypertension" in diseases_text and re.search(r"\b(fatigue|headache|dizzy|swelling)\b", text, re.IGNORECASE):
                return RouterDecision(
                    priority="HIGH",
                    route="SPECIALIST",
                    specialty="cardiology",
                    reason="Long-duration symptoms with hypertension history warrant cardiology evaluation.",
                )

        # General Physician fallback for mild, common, or non-specific complaints
        priority = "HIGH" if (is_long_duration and has_chronic_history) else "NORMAL"
        return RouterDecision(
            priority=priority,
            route="GENERAL",
            specialty=None,
            reason="Symptoms are mild, non-specific, or suitable for initial general physician assessment.",
        )
