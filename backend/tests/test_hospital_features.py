"""Production tests for appointment cancel/reschedule, Hospital KB RAG, and native streaming."""

from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database.session import get_db, init_db
from app.main import create_app
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.knowledge_service import HospitalKnowledgeService
from app.services.staff_auth_service import StaffAuthService
from app.services.tool_gateway import PolicyControlledToolGateway
from app.sources.excel_gp_source import ensure_sample_gp_excel
from scripts.seed_specialists import seed_specialists


@pytest.fixture()
def hospital_client(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "hospital_features.db"
    excel_file = tmp_path / "gp_doctors.xlsx"
    ensure_sample_gp_excel(excel_file)

    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    init_db(engine)
    TestSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    with TestSessionLocal() as db:
        seed_specialists(db)
        HospitalKnowledgeService(db).seed_defaults()
        svc = StaffAuthService(db)
        svc.create_user(
            username="admin_user",
            full_name="Hospital Admin",
            password="AdminStrongPassword!1",
            role="ADMIN",
        )
        svc.create_user(
            username="nurse_staff",
            full_name="Triage Nurse",
            password="StaffStrongPassword!1",
            role="STAFF",
        )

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
    with TestClient(app) as client:
        yield client


def test_appointment_reschedule_cancel_and_idor_protection(hospital_client):
    p1 = hospital_client.post("/api/sessions", json={"mode": "personal"}).json()
    p2 = hospital_client.post("/api/sessions", json={"mode": "personal"}).json()
    h1 = {"X-Patient-Session": p1["session_token"]}
    h2 = {"X-Patient-Session": p2["session_token"]}

    # Book SP001 first slot ("09:00 AM") for patient 1
    b1 = hospital_client.post(
        "/api/appointments/confirm",
        headers=h1,
        json={"doctor_id": "SP001", "doctor_type": "SPECIALIST", "slot": "09:00 AM"},
    )
    assert b1.status_code == 200
    assert b1.json()["booked"] is True

    # Book SP001 "04:00 PM" for patient 2
    b2 = hospital_client.post(
        "/api/appointments/confirm",
        headers=h2,
        json={"doctor_id": "SP001", "doctor_type": "SPECIALIST", "slot": "04:00 PM"},
    )
    assert b2.status_code == 200
    assert b2.json()["booked"] is True

    appts1 = hospital_client.get("/api/appointments/me", headers=h1).json()
    assert len(appts1) == 1
    appt_id = appts1[0]["id"]

    # Check open slots for reschedule (neither 09:00 AM nor 04:00 PM should appear)
    slots_res = hospital_client.get(f"/api/appointments/{appt_id}/slots", headers=h1)
    assert slots_res.status_code == 200
    assert "09:00 AM" not in slots_res.json()["available_slots"]
    assert "04:00 PM" not in slots_res.json()["available_slots"]
    assert "10:30 AM" in slots_res.json()["available_slots"]

    # Patient 2 cannot reschedule or cancel Patient 1's appointment (IDOR blocked -> 404)
    assert (
        hospital_client.patch(
            f"/api/appointments/{appt_id}/reschedule",
            headers=h2,
            json={"slot": "10:30 AM"},
        ).status_code
        == 404
    )
    assert hospital_client.delete(f"/api/appointments/{appt_id}", headers=h2).status_code == 404

    # Conflict on reschedule to patient 2's slot preserves patient 1's 09:00 AM slot
    conflict = hospital_client.patch(
        f"/api/appointments/{appt_id}/reschedule",
        headers=h1,
        json={"slot": "04:00 PM"},
    )
    assert conflict.status_code == 200
    assert conflict.json()["booked"] is False
    assert hospital_client.get("/api/appointments/me", headers=h1).json()[0]["slot"] == "09:00 AM"

    # Valid reschedule to 10:30 AM succeeds and frees 09:00 AM
    resched = hospital_client.patch(
        f"/api/appointments/{appt_id}/reschedule",
        headers=h1,
        json={"slot": "10:30 AM"},
    )
    assert resched.status_code == 200
    assert resched.json()["booked"] is True
    assert resched.json()["slot"] == "10:30 AM"

    # Cancel marks CANCELLED and frees 10:30 AM so patient 2 can now book it
    cancelled = hospital_client.delete(f"/api/appointments/{appt_id}", headers=h1)
    assert cancelled.status_code == 200
    assert cancelled.json()["cancelled"] is True
    p1_appts_after = hospital_client.get("/api/appointments/me", headers=h1).json()
    assert len(p1_appts_after) == 1
    assert p1_appts_after[0]["status"] == "CANCELLED"

    rebook = hospital_client.post(
        "/api/appointments/confirm",
        headers=h2,
        json={"doctor_id": "SP001", "doctor_type": "SPECIALIST", "slot": "10:30 AM"},
    )
    assert rebook.status_code == 200
    assert rebook.json()["booked"] is True


def test_hospital_knowledge_rag_and_admin_rbac(hospital_client):
    staff_tok = hospital_client.post(
        "/api/staff/login",
        json={"username": "nurse_staff", "password": "StaffStrongPassword!1"},
    ).json()["token"]
    assert (
        hospital_client.get("/api/admin/knowledge", headers={"X-Staff-Token": staff_tok}).status_code
        == 403
    )

    admin_tok = hospital_client.post(
        "/api/staff/login",
        json={"username": "admin_user", "password": "AdminStrongPassword!1"},
    ).json()["token"]
    docs = hospital_client.get("/api/admin/knowledge", headers={"X-Staff-Token": admin_tok})
    assert docs.status_code == 200
    assert len(docs.json()) >= 6

    created = hospital_client.post(
        "/api/admin/knowledge",
        headers={"X-Staff-Token": admin_tok},
        json={
            "title": "MRI Contrast Screening Policy",
            "category": "diagnostics",
            "content": "Patients scheduled for contrast MRI must bring a recent serum creatinine report.",
            "verified_by": "Chief Radiologist",
        },
    )
    assert created.status_code == 200
    doc_id = created.json()["id"]

    # Verify PolicyControlledToolGateway retrieves the verified article
    db_gen = hospital_client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        gw = PolicyControlledToolGateway(db=db, settings=Settings(), patient_id="P-KB")
        rag_res = gw.execute("search_hospital_knowledge", {"query": "contrast MRI creatinine", "category": "diagnostics"})
        assert rag_res["found"] is True
        assert any("MRI Contrast" in a["title"] for a in rag_res["articles"])
    finally:
        db_gen.close()

    # Archiving removes it from active RAG results
    toggled = hospital_client.patch(
        f"/api/admin/knowledge/{doc_id}/toggle",
        headers={"X-Staff-Token": admin_tok},
    )
    assert toggled.status_code == 200
    assert toggled.json()["active"] is False


def test_native_gemini_and_openai_streaming_with_tool_calls(hospital_client):
    db_gen = hospital_client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        settings = Settings()
        settings.llm_enabled = True

        # 1. Mock Gemini stream: turn 1 emits function_call, turn 2 streams native text chunks
        class FakeGeminiModels:
            def __init__(self):
                self.calls = 0

            def generate_content_stream(self, **_kwargs):
                self.calls += 1
                if self.calls == 1:
                    yield SimpleNamespace(
                        text=None,
                        function_calls=[SimpleNamespace(name="search_hospital_knowledge", args={"query": "fasting blood sugar"})],
                        candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                        usage_metadata=SimpleNamespace(prompt_token_count=25, candidates_token_count=10),
                    )
                else:
                    yield SimpleNamespace(text="Please fast ", function_calls=[], candidates=[], usage_metadata=None)
                    yield SimpleNamespace(
                        text="for 10-12 hours.",
                        function_calls=[],
                        candidates=[],
                        usage_metadata=SimpleNamespace(prompt_token_count=40, candidates_token_count=8),
                    )

        fake_gemini = SimpleNamespace(models=FakeGeminiModels())
        gw = PolicyControlledToolGateway(db=db, settings=settings, patient_id="P-STRM1")
        orch = AgentOrchestrator(settings=settings, gateway=gw, gemini_client=fake_gemini)
        events = list(orch.run_stream([], "Do I need to fast for FBS?", provider="gemini"))
        deltas = [val for kind, val in events if kind == "delta"]
        done = [val for kind, val in events if kind == "done"][0]
        assert deltas == ["Please fast ", "for 10-12 hours."]
        assert done.reply == "Please fast for 10-12 hours."
        assert "search_hospital_knowledge" in done.tools_invoked
        assert done.token_usage == {"prompt_tokens": 65, "completion_tokens": 18}

        # 2. Mock OpenAI stream: streams native delta chunks + usage
        class FakeOpenAIChat:
            def create(self, **_kwargs):
                yield SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello ", tool_calls=None))],
                    usage=None,
                )
                yield SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="how can I help?", tool_calls=None))],
                    usage=SimpleNamespace(prompt_tokens=20, completion_tokens=6),
                )

        fake_openai = SimpleNamespace(chat=SimpleNamespace(completions=FakeOpenAIChat()))
        gw2 = PolicyControlledToolGateway(db=db, settings=settings, patient_id="P-STRM2")
        orch2 = AgentOrchestrator(settings=settings, gateway=gw2, openai_client=fake_openai)
        events2 = list(orch2.run_stream([], "Hi", provider="openai"))
        assert [v for k, v in events2 if k == "delta"] == ["Hello ", "how can I help?"]
        done2 = [v for k, v in events2 if k == "done"][0]
        assert done2.token_usage == {"prompt_tokens": 20, "completion_tokens": 6}
    finally:
        db_gen.close()
