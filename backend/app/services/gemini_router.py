"""Google Gemini triage router with strict Pydantic validation."""

import json
from typing import Any, Optional
from google import genai
from google.genai import types

from app.schemas.triage import ChatRequest, RouterDecision
from app.services.openai_router import SYSTEM_PROMPT
from app.services.router_service import RouterService


class GeminiRouter(RouterService):
    """Optional online AI router using the official Google GenAI SDK."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        timeout_seconds: float = 15.0,
        client: Optional[Any] = None,
    ) -> None:
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
        )

    def decide(self, request: ChatRequest) -> RouterDecision:
        """Call Gemini and validate the structured JSON response via Pydantic."""
        user_payload = {
            "age": request.age,
            "gender": request.gender,
            "problem": request.problem,
            "days_suffering": request.days_suffering,
            "other_diseases": request.other_diseases,
        }

        response = self.client.models.generate_content(
            model=self.model,
            contents=json.dumps(user_payload),
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0,
                response_mime_type="application/json",
            ),
        )

        raw_content = getattr(response, "text", None) or ""
        parsed = json.loads(raw_content)
        decision = RouterDecision.model_validate(parsed)

        if decision.route == "SPECIALIST" and decision.specialty is None:
            raise ValueError("SPECIALIST route requires a valid specialty.")
        if decision.route != "SPECIALIST":
            decision = decision.model_copy(update={"specialty": None})
        if decision.route == "EMERGENCY":
            decision = decision.model_copy(update={"priority": "EMERGENCY"})
        return decision
