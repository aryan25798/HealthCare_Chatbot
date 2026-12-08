"""Phase 11 tests: AgentOrchestrator (OpenAI & Gemini tool-calling), conversation memory, and /api/converse."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database.session import Base, get_db
from app.main import create_app
from app.services.agent_orchestrator import AgentOrchestrator, ProviderUnavailableError
from app.services.conversation_service import ConversationManager
from app.services.tool_gateway import PolicyControlledToolGateway
from app.sources.excel_gp_source import ensure_sample_gp_excel
from scripts.seed_specialists import seed_specialists


@pytest.fixture()
def agent_db(tmp_path: Path):
    db_file = tmp_path / "agent_test.db"
    excel_file = tmp_path / "gp_doctors.xlsx"
    ensure_sample_gp_excel(excel_file)

    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestSessionLocal() as db:
        seed_specialists(db)

    settings = Settings()
    settings.gp_excel_path = str(excel_file)
    settings.llm_enabled = True
    settings.openai_api_key = "test-openai"
    settings.gemini_api_key = "test-gemini"
    return TestSessionLocal, settings


def test_openai_tool_calling_loop_and_no_premature_doctor(agent_db):
    TestSessionLocal, settings = agent_db

    # 1. Greeting turn: no tool calls
    greeting_client = MagicMock()
    greeting_client.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="Hello! I'm CareRoute. How can I help you today?",
                    tool_calls=None,
                )
            )
        ],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=12),
    )
    with TestSessionLocal() as db:
        gw = PolicyControlledToolGateway(db, settings, "P-OAI-1")
        orch = AgentOrchestrator(settings, gw, openai_client=greeting_client)
        res = orch.run([], "Hi", provider="openai")
        assert "CareRoute" in res.reply
        assert res.doctor is None
        assert res.tools_invoked == []

    # 2. Tool-calling turn: search_general_physicians -> final response
    tool_client = MagicMock()
    tc = SimpleNamespace(
        id="call_1",
        function=SimpleNamespace(name="search_general_physicians", arguments="{}"),
    )
    tool_client.chat.completions.create.side_effect = [
        SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))],
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=8),
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="Based on your symptoms, I recommend Dr. Ananya Sharma.",
                        tool_calls=None,
                    )
                )
            ],
            usage=SimpleNamespace(prompt_tokens=40, completion_tokens=15),
        ),
    ]
    with TestSessionLocal() as db:
        gw = PolicyControlledToolGateway(db, settings, "P-OAI-2")
        orch = AgentOrchestrator(settings, gw, openai_client=tool_client)
        res = orch.run(
            [{"role": "user", "content": "I have mild fever"}, {"role": "assistant", "content": "How many days?"}],
            "3 days",
            provider="openai",
        )
        assert res.doctor is not None
        assert res.doctor["doctor_id"] == "GP001"
        assert "search_general_physicians" in res.tools_invoked
        assert "Dr. Ananya Sharma" in res.reply


def test_gemini_tool_calling_loop(agent_db):
    TestSessionLocal, settings = agent_db
    gemini_client = MagicMock()
    fc = SimpleNamespace(name="search_specialists", args={"specialty": "dermatology"})
    gemini_client.models.generate_content.side_effect = [
        SimpleNamespace(
            function_calls=[fc],
            candidates=[SimpleNamespace(content="model_fc_turn")],
            text="",
        ),
        SimpleNamespace(
            function_calls=[],
            text="I found Dr. Priya Menon (dermatology) who can help with your skin rash.",
        ),
    ]

    with TestSessionLocal() as db:
        gw = PolicyControlledToolGateway(db, settings, "P-GEM-1")
        orch = AgentOrchestrator(settings, gw, gemini_client=gemini_client)
        res = orch.run([], "I have had an itchy skin rash for 2 weeks", provider="gemini")
        assert res.provider == "gemini"
        assert res.doctor is not None
        assert res.doctor["qualification_or_specialty"] == "dermatology"
        assert "search_specialists" in res.tools_invoked


def test_tool_gateway_enforces_one_source_only_per_turn(agent_db):
    TestSessionLocal, settings = agent_db
    with TestSessionLocal() as db:
        gw = PolicyControlledToolGateway(db, settings, "P-ISO")
        gp_res = gw.execute("search_general_physicians", {})
        assert gp_res["found"] is True

        # Second call to opposite source in same turn must be blocked
        spec_res = gw.execute("search_specialists", {"specialty": "cardiology"})
        assert "error" in spec_res
        assert "policy violation" in spec_res["error"].lower()


def test_conversation_memory_isolated_between_patients(agent_db):
    TestSessionLocal, _ = agent_db
    with TestSessionLocal() as db:
        cm = ConversationManager(db)
        cm.append_message("PAT-A", "user", "Secret symptom for A")
        cm.append_message("PAT-B", "user", "Symptom for B")

        hist_a = cm.get_history("PAT-A")
        hist_b = cm.get_history("PAT-B")
        assert len(hist_a) == 1 and "Secret symptom for A" in hist_a[0]["content"]
        assert len(hist_b) == 1 and "Secret symptom for A" not in hist_b[0]["content"]


def test_no_silent_fallback_when_provider_unconfigured_and_emergency_still_works(agent_db, monkeypatch):
    TestSessionLocal, settings = agent_db
    settings.openai_api_key = ""
    settings.gemini_api_key = ""

    import app.main as main_mod
    monkeypatch.setattr(main_mod, "SessionLocal", TestSessionLocal)

    app = create_app()

    def override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    from app.config import get_settings
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as client:
        sess = client.post("/api/sessions", json={"mode": "personal"}).json()
        headers = {"X-Patient-Session": sess["session_token"]}

        # Provider unconfigured -> honest 503, NO silent rule-based fallback
        res = client.post(
            "/api/converse",
            headers=headers,
            json={"message": "Hi", "provider": "openai"},
        )
        assert res.status_code == 503
        assert "OPENAI_API_KEY" in res.json()["detail"]

        # Deterministic emergency STILL works even when AI keys are missing
        em = client.post(
            "/api/converse",
            headers=headers,
            json={"message": "I have severe chest pain", "provider": "openai"},
        )
        assert em.status_code == 200
        assert em.json()["emergency"] is True
        assert "112" in em.json()["reply"]

        # Confirm GP and Specialist appointments via /api/appointments/confirm
        gp_book = client.post(
            "/api/appointments/confirm",
            headers=headers,
            json={"doctor_id": "GP001", "doctor_type": "GENERAL", "slot": "11:30 AM"},
        )
        assert gp_book.status_code == 200
        assert gp_book.json()["booked"] is True
        assert gp_book.json()["slot"] == "11:30 AM"

        sp_book = client.post(
            "/api/appointments/confirm",
            headers=headers,
            json={"doctor_id": "SP001", "doctor_type": "SPECIALIST", "slot": "10:30 AM"},
        )
        assert sp_book.status_code == 200
        assert sp_book.json()["booked"] is True
        assert sp_book.json()["slot"] == "10:30 AM"
