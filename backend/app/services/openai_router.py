"""OpenAI-powered triage router with strict Pydantic validation and fallback."""

import json
from typing import Any, Optional
from openai import OpenAI
from pydantic import ValidationError

from app.schemas.triage import ChatRequest, RouterDecision
from app.services.emergency_checker import EmergencySafetyChecker
from app.services.router_service import RouterService
from app.services.rule_based_router import RuleBasedRouter


SYSTEM_PROMPT = """You are a clinical triage routing assistant. Analyze the patient's age, gender, problem description, days suffering, and other diseases.
Return ONLY a valid JSON object with these exact keys:
- "priority": one of "EMERGENCY", "HIGH", "NORMAL"
- "route": one of "EMERGENCY", "GENERAL", "SPECIALIST"
- "specialty": one of "cardiology", "dermatology", "orthopedics", "neurology", "ENT", "gastroenterology", "pediatrics", or null (must be null unless route is "SPECIALIST", and must be one of the 7 specialties when route is "SPECIALIST")
- "reason": concise 1-sentence routing rationale (do not prescribe medication or invent a diagnosis).
- "is_medical": boolean (true for health/symptom queries; false ONLY if the message is clearly non-medical such as greetings, weather, jokes, coding, or trivia, in which case set route="GENERAL", priority="NORMAL", specialty=null).

Rules:
- Never invent doctor names, doctor IDs, or clinics.
- Route children under 12 to SPECIALIST with specialty "pediatrics" unless EMERGENCY.
- Route mild, common, or unclear symptoms to "GENERAL" with specialty null.
- Route life-threatening symptoms to "EMERGENCY" with priority "EMERGENCY" and specialty null."""


class OpenAIRouter(RouterService):
    """Primary online AI router using the official OpenAI Python SDK."""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float = 15.0,
        client: Optional[Any] = None,
    ) -> None:
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.client = client or OpenAI(api_key=api_key, timeout=timeout_seconds)

    def decide(self, request: ChatRequest) -> RouterDecision:
        """Call OpenAI and validate the structured JSON response via Pydantic."""
        user_payload = {
            "age": request.age,
            "gender": request.gender,
            "problem": request.problem,
            "days_suffering": request.days_suffering,
            "other_diseases": request.other_diseases,
        }

        completion = self.client.chat.completions.create(
            model=self.model,
            temperature=0,
            timeout=self.timeout_seconds,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(user_payload)},
            ],
        )

        raw_content = completion.choices[0].message.content or ""
        parsed = json.loads(raw_content)
        decision = RouterDecision.model_validate(parsed)

        if decision.route == "SPECIALIST" and decision.specialty is None:
            raise ValueError("SPECIALIST route requires a valid specialty.")
        if decision.route != "SPECIALIST":
            decision = decision.model_copy(update={"specialty": None})
        if decision.route == "EMERGENCY":
            decision = decision.model_copy(update={"priority": "EMERGENCY"})
        return decision


class HybridTriageRouter(RouterService):
    """Coordinates EmergencySafetyChecker, OpenAI/Gemini AI routers, and RuleBasedRouter fallback."""

    def __init__(
        self,
        emergency_checker: Optional[EmergencySafetyChecker] = None,
        openai_router: Optional[OpenAIRouter] = None,
        gemini_router: Optional[RouterService] = None,
        rule_based_router: Optional[RuleBasedRouter] = None,
        primary_provider: str = "openai",
        llm_enabled: bool = False,
    ) -> None:
        self.emergency_checker = emergency_checker or EmergencySafetyChecker()
        self.rule_based_router = rule_based_router or RuleBasedRouter(self.emergency_checker)
        self.openai_router = openai_router
        self.gemini_router = gemini_router
        self.primary_provider = primary_provider.strip().lower()
        self.llm_enabled = llm_enabled and (
            openai_router is not None or gemini_router is not None
        )

    def _ordered_ai_routers(self) -> list[RouterService]:
        if self.primary_provider == "gemini":
            candidates = [self.gemini_router, self.openai_router]
        else:
            candidates = [self.openai_router, self.gemini_router]
        return [router for router in candidates if router is not None]

    def decide(self, request: ChatRequest) -> RouterDecision:
        # 1. Deterministic emergency check ALWAYS runs first
        emergency = self.emergency_checker.check(request)
        if emergency is not None:
            return emergency

        # 2. Offline or LLM disabled -> RuleBasedRouter directly
        if not self.llm_enabled:
            return self.rule_based_router.decide(request)

        # 3. Online AI routing chain with safe fallback on any error
        for ai_router in self._ordered_ai_routers():
            try:
                return ai_router.decide(request)
            except (json.JSONDecodeError, ValidationError, ValueError, TimeoutError, Exception):
                continue

        return self.rule_based_router.decide(request)
