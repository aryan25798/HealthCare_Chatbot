"""Phase 3 tests: 30+ parametrized routing cases, OpenAI fallback, and strict one-source-only dispatcher."""

import json
from unittest.mock import MagicMock
import pytest

from app.config import Settings
from app.schemas.triage import ChatRequest, DoctorCandidate, RouterDecision
from app.services.dispatcher import Dispatcher
from app.services.emergency_checker import EmergencySafetyChecker
from app.services.gemini_router import GeminiRouter
from app.services.openai_router import HybridTriageRouter, OpenAIRouter
from app.services.rule_based_router import RuleBasedRouter


ROUTING_CASES = [
    # Emergency cases (6)
    ("E01", 55, "M", "I have severe chest pain radiating to my arm", 1, [], "EMERGENCY", "EMERGENCY", None),
    ("E02", 42, "F", "Sudden difficulty breathing and gasping for air", 1, [], "EMERGENCY", "EMERGENCY", None),
    ("E03", 67, "M", "Face drooping and slurred speech since morning", 0, ["hypertension"], "EMERGENCY", "EMERGENCY", None),
    ("E04", 29, "F", "Heavy bleeding from a deep cut that will not stop", 0, [], "EMERGENCY", "EMERGENCY", None),
    ("E05", 61, "M", "Patient is unconscious and unresponsive", 0, [], "EMERGENCY", "EMERGENCY", None),
    ("E06", 24, "O", "Having repeated seizures since 20 minutes", 0, [], "EMERGENCY", "EMERGENCY", None),
    # GP / mild / vague cases (7)
    ("G01", 28, "M", "Mild fever and body ache since yesterday", 2, [], "GENERAL", "NORMAL", None),
    ("G02", 34, "F", "Runny nose and mild sneezing", 3, [], "GENERAL", "NORMAL", None),
    ("G03", 45, "M", "General tiredness and mild fatigue", 4, [], "GENERAL", "NORMAL", None),
    ("G04", 22, "F", "Not feeling well overall, low energy", 1, [], "GENERAL", "NORMAL", None),
    ("G05", 39, "M", "Routine health checkup needed", 1, [], "GENERAL", "NORMAL", None),
    ("G06", 31, "O", "Mild cough without fever", 3, [], "GENERAL", "NORMAL", None),
    ("G07", 50, "F", "Mild throat irritation since 2 days", 2, [], "GENERAL", "NORMAL", None),
    # Specialist: cardiology (3)
    ("S01", 52, "M", "Experiencing palpitations and irregular heartbeat", 5, [], "SPECIALIST", "NORMAL", "cardiology"),
    ("S02", 60, "F", "Racing heart episodes with hypertension", 20, ["hypertension"], "SPECIALIST", "HIGH", "cardiology"),
    ("S03", 48, "M", "Mild chest discomfort while walking uphill", 18, ["diabetes"], "SPECIALIST", "HIGH", "cardiology"),
    # Specialist: dermatology (3)
    ("S04", 26, "F", "Red itchy skin rash on both arms", 6, [], "SPECIALIST", "NORMAL", "dermatology"),
    ("S05", 33, "M", "Persistent eczema flare up on neck", 21, [], "SPECIALIST", "HIGH", "dermatology"),
    ("S06", 19, "O", "Painful hives and allergic dermatitis", 4, ["asthma"], "SPECIALIST", "HIGH", "dermatology"),
    # Specialist: orthopedics (3)
    ("S07", 44, "M", "Severe knee pain when climbing stairs", 10, [], "SPECIALIST", "NORMAL", "orthopedics"),
    ("S08", 58, "F", "Chronic lower back pain and sciatica", 30, [], "SPECIALIST", "HIGH", "orthopedics"),
    ("S09", 25, "M", "Swollen ankle after sprain during football", 2, [], "SPECIALIST", "NORMAL", "orthopedics"),
    # Specialist: neurology (3)
    ("S10", 35, "F", "Recurring migraine headaches with sensitivity to light", 7, [], "SPECIALIST", "NORMAL", "neurology"),
    ("S11", 62, "M", "Numbness and tingling in both feet", 25, ["diabetes"], "SPECIALIST", "HIGH", "neurology"),
    ("S12", 49, "F", "Frequent vertigo and dizziness episodes", 16, [], "SPECIALIST", "HIGH", "neurology"),
    # Specialist: ENT (3)
    ("S13", 30, "M", "Sharp ear pain and reduced hearing", 4, [], "SPECIALIST", "NORMAL", "ENT"),
    ("S14", 41, "F", "Chronic sinusitis and nasal blockage", 22, [], "SPECIALIST", "HIGH", "ENT"),
    ("S15", 27, "O", "Persistent tinnitus ringing in left ear", 18, [], "SPECIALIST", "HIGH", "ENT"),
    # Specialist: gastroenterology (3)
    ("S16", 38, "M", "Frequent acid reflux and heartburn after meals", 10, [], "SPECIALIST", "NORMAL", "gastroenterology"),
    ("S17", 46, "F", "Chronic abdominal pain and bloating", 20, [], "SPECIALIST", "HIGH", "gastroenterology"),
    ("S18", 53, "M", "Persistent gastritis and stomach pain", 12, ["diabetes"], "SPECIALIST", "HIGH", "gastroenterology"),
    # Pediatric cases (3)
    ("P01", 5, "M", "Child has mild fever and cough", 2, [], "SPECIALIST", "NORMAL", "pediatrics"),
    ("P02", 9, "F", "Child has earache and fever", 6, [], "SPECIALIST", "HIGH", "pediatrics"),
    ("P03", 2, "O", "Toddler with skin rash and poor appetite", 1, ["asthma"], "SPECIALIST", "HIGH", "pediatrics"),
]


@pytest.mark.parametrize(
    "case_id,age,gender,problem,days,other_diseases,expected_route,expected_priority,expected_specialty",
    ROUTING_CASES,
)
def test_rule_based_router_34_cases(
    case_id,
    age,
    gender,
    problem,
    days,
    other_diseases,
    expected_route,
    expected_priority,
    expected_specialty,
):
    router = RuleBasedRouter()
    req = ChatRequest(
        patient_id=f"PAT-{case_id}",
        age=age,
        gender=gender,
        problem=problem,
        days_suffering=days,
        other_diseases=other_diseases,
    )
    decision = router.decide(req)
    assert decision.route == expected_route
    assert decision.priority == expected_priority
    assert decision.specialty == expected_specialty


def _make_gp() -> DoctorCandidate:
    return DoctorCandidate(
        doctor_id="GP001",
        name="Dr. Ananya Sharma",
        qualification_or_specialty="MBBS",
        description="General physician",
        available_slots=["09:00 AM"],
        source="EXCEL",
    )


def _make_specialist(specialty: str = "cardiology") -> DoctorCandidate:
    return DoctorCandidate(
        doctor_id="SP001",
        name="Dr. Arvind Kulkarni",
        qualification_or_specialty=specialty,
        description="Senior specialist",
        available_slots=["10:30 AM"],
        source="DB",
    )


def test_dispatcher_emergency_calls_zero_sources():
    gp_source = MagicMock()
    specialist_source = MagicMock()
    dispatcher = Dispatcher(gp_source, specialist_source)

    decision = RouterDecision(
        priority="EMERGENCY",
        route="EMERGENCY",
        specialty=None,
        reason="Severe chest pain.",
    )
    result = dispatcher.dispatch(decision)

    assert result.response_type == "EMERGENCY"
    assert result.source_used == "NONE"
    assert result.doctor is None
    gp_source.get_available_gp.assert_not_called()
    specialist_source.get_specialist_by_specialty.assert_not_called()
    joined = " ".join(result.procedure)
    assert "112" in joined
    assert "108" in joined
    assert "Do not travel alone" in joined


def test_dispatcher_general_calls_only_excel():
    gp_source = MagicMock()
    gp_source.get_available_gp.return_value = _make_gp()
    specialist_source = MagicMock()
    dispatcher = Dispatcher(gp_source, specialist_source)

    decision = RouterDecision(
        priority="NORMAL",
        route="GENERAL",
        specialty=None,
        reason="Mild viral fever.",
    )
    result = dispatcher.dispatch(decision)

    assert result.response_type == "PHYSICIAN"
    assert result.source_used == "EXCEL"
    assert result.doctor is not None
    gp_source.get_available_gp.assert_called_once()
    specialist_source.get_specialist_by_specialty.assert_not_called()


def test_dispatcher_specialist_calls_only_db():
    gp_source = MagicMock()
    specialist_source = MagicMock()
    specialist_source.get_specialist_by_specialty.return_value = _make_specialist("cardiology")
    dispatcher = Dispatcher(gp_source, specialist_source)

    decision = RouterDecision(
        priority="HIGH",
        route="SPECIALIST",
        specialty="cardiology",
        reason="Palpitations.",
    )
    result = dispatcher.dispatch(decision)

    assert result.response_type == "SPECIALIST"
    assert result.source_used == "DB"
    assert result.doctor is not None
    specialist_source.get_specialist_by_specialty.assert_called_once_with("cardiology")
    gp_source.get_available_gp.assert_not_called()


def test_dispatcher_missing_gp_returns_refer_without_calling_db():
    gp_source = MagicMock()
    gp_source.get_available_gp.return_value = None
    specialist_source = MagicMock()
    dispatcher = Dispatcher(gp_source, specialist_source)

    decision = RouterDecision(
        priority="NORMAL",
        route="GENERAL",
        specialty=None,
        reason="Mild cold.",
    )
    result = dispatcher.dispatch(decision)

    assert result.response_type == "REFER"
    assert result.status == "REFER"
    assert result.source_used == "EXCEL"
    assert result.doctor is None
    gp_source.get_available_gp.assert_called_once()
    specialist_source.get_specialist_by_specialty.assert_not_called()


def test_dispatcher_missing_specialist_returns_refer_without_calling_excel():
    gp_source = MagicMock()
    specialist_source = MagicMock()
    specialist_source.get_specialist_by_specialty.return_value = None
    dispatcher = Dispatcher(gp_source, specialist_source)

    decision = RouterDecision(
        priority="NORMAL",
        route="SPECIALIST",
        specialty="neurology",
        reason="Migraine.",
    )
    result = dispatcher.dispatch(decision)

    assert result.response_type == "REFER"
    assert result.status == "REFER"
    assert result.source_used == "DB"
    assert result.doctor is None
    specialist_source.get_specialist_by_specialty.assert_called_once_with("neurology")
    gp_source.get_available_gp.assert_not_called()


def _mock_openai_response(content: str):
    mock_client = MagicMock()
    mock_message = MagicMock()
    mock_message.content = content
    mock_choice = MagicMock()
    mock_choice.message = mock_message
    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_completion
    return mock_client


def test_openai_valid_response_passes_pydantic():
    client = _mock_openai_response(
        json.dumps(
            {
                "priority": "HIGH",
                "route": "SPECIALIST",
                "specialty": "neurology",
                "reason": "Persistent migraines warrant neurology evaluation.",
            }
        )
    )
    ai_router = OpenAIRouter(api_key="test-key", model="gpt-4o-mini", client=client)
    hybrid = HybridTriageRouter(openai_router=ai_router, llm_enabled=True)

    req = ChatRequest(
        patient_id="P200",
        age=33,
        gender="F",
        problem="Frequent headaches for 3 weeks",
        days_suffering=21,
        other_diseases=[],
    )
    decision = hybrid.decide(req)
    assert decision.route == "SPECIALIST"
    assert decision.specialty == "neurology"
    assert decision.priority == "HIGH"
    client.chat.completions.create.assert_called_once()


def test_openai_disabled_uses_rule_based_router():
    client = _mock_openai_response("{}")
    ai_router = OpenAIRouter(api_key="test-key", model="gpt-4o-mini", client=client)
    hybrid = HybridTriageRouter(openai_router=ai_router, llm_enabled=False)

    req = ChatRequest(
        patient_id="P201",
        age=30,
        gender="M",
        problem="Mild fever",
        days_suffering=2,
    )
    decision = hybrid.decide(req)
    assert decision.route == "GENERAL"
    client.chat.completions.create.assert_not_called()


def test_missing_openai_key_does_not_crash(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("LLM_ENABLED", "true")
    settings = Settings()
    assert settings.is_openai_configured is False


@pytest.mark.parametrize(
    "bad_payload",
    [
        "not valid json {{{",
        json.dumps({"priority": "NORMAL", "route": "INVALID_ROUTE", "specialty": None, "reason": "bad"}),
        json.dumps({"priority": "NORMAL", "route": "SPECIALIST", "specialty": "oncology", "reason": "bad"}),
        json.dumps({"priority": "NORMAL", "route": "SPECIALIST", "specialty": None, "reason": "missing spec"}),
    ],
)
def test_openai_invalid_outputs_fall_back_to_rule_based(bad_payload):
    client = _mock_openai_response(bad_payload)
    ai_router = OpenAIRouter(api_key="test-key", model="gpt-4o-mini", client=client)
    hybrid = HybridTriageRouter(openai_router=ai_router, llm_enabled=True)

    req = ChatRequest(
        patient_id="P202",
        age=40,
        gender="M",
        problem="Knee pain for 10 days",
        days_suffering=10,
    )
    decision = hybrid.decide(req)
    assert decision.route == "SPECIALIST"
    assert decision.specialty == "orthopedics"


def test_openai_timeout_falls_back_to_rule_based():
    client = MagicMock()
    client.chat.completions.create.side_effect = TimeoutError("Request timed out")
    ai_router = OpenAIRouter(api_key="test-key", model="gpt-4o-mini", client=client)
    hybrid = HybridTriageRouter(openai_router=ai_router, llm_enabled=True)

    req = ChatRequest(
        patient_id="P203",
        age=28,
        gender="F",
        problem="Mild cold and runny nose",
        days_suffering=2,
    )
    decision = hybrid.decide(req)
    assert decision.route == "GENERAL"


def test_openai_api_exception_falls_back_to_rule_based():
    client = MagicMock()
    client.chat.completions.create.side_effect = RuntimeError("API unavailable")
    ai_router = OpenAIRouter(api_key="test-key", model="gpt-4o-mini", client=client)
    hybrid = HybridTriageRouter(openai_router=ai_router, llm_enabled=True)

    req = ChatRequest(
        patient_id="P204",
        age=45,
        gender="M",
        problem="Skin rash on arms",
        days_suffering=5,
    )
    decision = hybrid.decide(req)
    assert decision.route == "SPECIALIST"
    assert decision.specialty == "dermatology"


def test_emergency_safety_override_never_downgraded_by_openai():
    client = _mock_openai_response(
        json.dumps(
            {
                "priority": "NORMAL",
                "route": "GENERAL",
                "specialty": None,
                "reason": "Should never be reached",
            }
        )
    )
    ai_router = OpenAIRouter(api_key="test-key", model="gpt-4o-mini", client=client)
    hybrid = HybridTriageRouter(openai_router=ai_router, llm_enabled=True)

    req = ChatRequest(
        patient_id="P205",
        age=55,
        gender="M",
        problem="Severe chest pain and shortness of breath",
        days_suffering=1,
    )
    decision = hybrid.decide(req)
    assert decision.route == "EMERGENCY"
    assert decision.priority == "EMERGENCY"
    client.chat.completions.create.assert_not_called()


def test_openai_router_cannot_perform_doctor_lookup():
    ai_router = OpenAIRouter(api_key="test-key", model="gpt-4o-mini", client=MagicMock())
    assert not hasattr(ai_router, "gp_source")
    assert not hasattr(ai_router, "specialist_source")
    assert not hasattr(ai_router, "db")


def _mock_gemini_response(content: str):
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = content
    mock_client.models.generate_content.return_value = mock_response
    return mock_client


def test_gemini_valid_response_passes_pydantic():
    client = _mock_gemini_response(
        json.dumps(
            {
                "priority": "NORMAL",
                "route": "SPECIALIST",
                "specialty": "dermatology",
                "reason": "Persistent skin rash warrants dermatology evaluation.",
            }
        )
    )
    gemini_router = GeminiRouter(api_key="test-gemini-key", client=client)
    hybrid = HybridTriageRouter(
        gemini_router=gemini_router,
        primary_provider="gemini",
        llm_enabled=True,
    )

    req = ChatRequest(
        patient_id="P210",
        age=29,
        gender="F",
        problem="Itchy skin rash for 6 days",
        days_suffering=6,
    )
    decision = hybrid.decide(req)
    assert decision.route == "SPECIALIST"
    assert decision.specialty == "dermatology"
    client.models.generate_content.assert_called_once()


def test_openai_failure_falls_back_to_gemini_then_rule_based():
    openai_client = MagicMock()
    openai_client.chat.completions.create.side_effect = RuntimeError("OpenAI down")
    ai_router = OpenAIRouter(api_key="test-key", model="gpt-4o-mini", client=openai_client)

    gemini_client = _mock_gemini_response(
        json.dumps(
            {
                "priority": "HIGH",
                "route": "SPECIALIST",
                "specialty": "ENT",
                "reason": "Chronic sinusitis routed to ENT.",
            }
        )
    )
    gemini_router = GeminiRouter(api_key="test-gemini-key", client=gemini_client)

    hybrid = HybridTriageRouter(
        openai_router=ai_router,
        gemini_router=gemini_router,
        primary_provider="openai",
        llm_enabled=True,
    )
    req = ChatRequest(
        patient_id="P211",
        age=36,
        gender="M",
        problem="Sinusitis and nasal blockage",
        days_suffering=20,
    )
    decision = hybrid.decide(req)
    assert decision.route == "SPECIALIST"
    assert decision.specialty == "ENT"
    openai_client.chat.completions.create.assert_called_once()
    gemini_client.models.generate_content.assert_called_once()


def test_gemini_invalid_json_falls_back_to_rule_based():
    gemini_client = _mock_gemini_response("not valid json")
    gemini_router = GeminiRouter(api_key="test-gemini-key", client=gemini_client)
    hybrid = HybridTriageRouter(
        gemini_router=gemini_router,
        primary_provider="gemini",
        llm_enabled=True,
    )

    req = ChatRequest(
        patient_id="P212",
        age=25,
        gender="M",
        problem="Mild cold and runny nose",
        days_suffering=2,
    )
    decision = hybrid.decide(req)
    assert decision.route == "GENERAL"


def test_gemini_cannot_perform_doctor_lookup():
    gemini_router = GeminiRouter(api_key="test-gemini-key", client=MagicMock())
    assert not hasattr(gemini_router, "gp_source")
    assert not hasattr(gemini_router, "specialist_source")
    assert not hasattr(gemini_router, "db")


@pytest.mark.parametrize(
    "query",
    [
        "Hello",
        "What is the weather today?",
        "Tell me a joke",
        "Write python code for sorting",
    ],
)
def test_non_medical_queries_marked_and_call_zero_sources(query):
    router = RuleBasedRouter()
    req = ChatRequest(
        patient_id="P-NONMED",
        age=30,
        gender="O",
        problem=query,
        days_suffering=0,
    )
    decision = router.decide(req)
    assert decision.is_medical is False

    gp_source = MagicMock()
    specialist_source = MagicMock()
    result = Dispatcher(gp_source, specialist_source).dispatch(decision)
    assert result.response_type == "REFER"
    assert result.source_used == "NONE"
    assert result.doctor is None
    gp_source.get_available_gp.assert_not_called()
    specialist_source.get_specialist_by_specialty.assert_not_called()
