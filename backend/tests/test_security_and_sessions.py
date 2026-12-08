"""Phase 10 security, session isolation, kiosk termination, RBAC, and slot selection tests."""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routes import get_gp_source, get_triage_router
from app.config import get_settings
from app.database.session import Base, get_db
from app.main import create_app
from app.services.openai_router import HybridTriageRouter
from app.sources.excel_gp_source import ExcelGpSource, ensure_sample_gp_excel
from scripts.seed_specialists import seed_specialists


@pytest.fixture()
def sec_client(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "sec_triage.db"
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

    import app.main as main_mod
    monkeypatch.setattr(main_mod, "SessionLocal", TestSessionLocal)

    settings = get_settings()
    monkeypatch.setattr(settings, "staff_api_token", "staff-sec-token")
    monkeypatch.setattr(settings, "kiosk_idle_timeout_seconds", 60)

    app = create_app()

    def override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_gp_source] = lambda: ExcelGpSource(excel_file)
    app.dependency_overrides[get_triage_router] = lambda: HybridTriageRouter(llm_enabled=False)

    with TestClient(app) as client:
        yield client


def test_kiosk_session_lifecycle_and_termination(sec_client):
    created = sec_client.post("/api/sessions", json={"mode": "kiosk"})
    assert created.status_code == 200
    data = created.json()
    token = data["session_token"]
    patient_id = data["patient_id"]
    assert data["mode"] == "kiosk"
    assert patient_id.startswith("K-")

    # Valid session works
    me = sec_client.get("/api/sessions/current", headers={"X-Patient-Session": token})
    assert me.status_code == 200
    assert me.json()["patient_id"] == patient_id

    # Cross-patient IDOR attempt blocked with 403
    spoof = sec_client.post(
        "/api/chat",
        headers={"X-Patient-Session": token},
        json={
            "patient_id": "OTHER-PATIENT",
            "age": 30,
            "gender": "M",
            "problem": "Mild fever",
            "days_suffering": 1,
        },
    )
    assert spoof.status_code == 403

    # End Session terminates server-side
    ended = sec_client.delete("/api/sessions/current", headers={"X-Patient-Session": token})
    assert ended.status_code == 200
    assert ended.json()["terminated"] is True

    # Replay after termination must fail with 401
    replay = sec_client.get("/api/sessions/current", headers={"X-Patient-Session": token})
    assert replay.status_code == 401


def test_patient_cannot_access_staff_logs_and_appointments_are_scoped(sec_client):
    s1 = sec_client.post("/api/sessions", json={"mode": "personal"}).json()
    s2 = sec_client.post("/api/sessions", json={"mode": "personal"}).json()

    # Patient session cannot read staff audit logs
    forbidden = sec_client.get("/api/logs", headers={"X-Patient-Session": s1["session_token"]})
    assert forbidden.status_code == 403

    # Book a specific slot for Patient 1
    book1 = sec_client.post(
        "/api/chat",
        headers={"X-Patient-Session": s1["session_token"]},
        json={
            "patient_id": s1["patient_id"],
            "age": 32,
            "gender": "F",
            "problem": "Mild cold",
            "days_suffering": 2,
            "confirm_appointment": True,
            "selected_slot": "10:00 AM",
        },
    )
    assert book1.status_code == 200
    assert book1.json()["appointment"]["booked"] is True
    assert book1.json()["appointment"]["slot"] == "10:00 AM"
    assert "10:00 AM" not in book1.json()["doctor"]["available_slots"]

    # Patient 1 sees only their own appointment; Patient 2 sees zero
    appts1 = sec_client.get(
        "/api/appointments/me", headers={"X-Patient-Session": s1["session_token"]}
    ).json()
    appts2 = sec_client.get(
        "/api/appointments/me", headers={"X-Patient-Session": s2["session_token"]}
    ).json()
    assert len(appts1) == 1
    assert appts1[0]["patient_id"] == s1["patient_id"]
    assert len(appts2) == 0


def test_security_headers_and_readiness_endpoint(sec_client):
    ready = sec_client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["ready"] is True
    assert ready.headers["X-Content-Type-Options"] == "nosniff"
    assert ready.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in ready.headers
