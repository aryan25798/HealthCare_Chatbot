"""Phase 4 tests: Appointments, double-booking prevention, audit logging, REFER, and privacy."""

from pathlib import Path
from unittest.mock import MagicMock
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.api.routes import get_gp_source, get_specialist_source, get_triage_router
from app.database.session import Base, get_db
from app.main import create_app
from app.models.appointment import Appointment
from app.models.triage_log import TriageLog
from app.services.appointment_service import AppointmentService
from app.services.openai_router import HybridTriageRouter
from app.sources.db_specialist_source import DbSpecialistSource
from app.sources.excel_gp_source import ExcelGpSource, ensure_sample_gp_excel
from scripts.seed_specialists import seed_specialists


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_triage.db"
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

    app = create_app()

    def override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    def override_gp_source():
        return ExcelGpSource(excel_file)

    def override_triage_router():
        return HybridTriageRouter(llm_enabled=False)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_gp_source] = override_gp_source
    app.dependency_overrides[get_triage_router] = override_triage_router

    with TestClient(app) as client:
        yield client, TestSessionLocal, excel_file, app


def test_unconfirmed_appointment_not_booked_and_logged(test_env):
    client, TestSessionLocal, _, _ = test_env
    symptom = "Mild fever and body ache unique_secret_phrase_123"
    resp = client.post(
        "/api/chat",
        json={
            "patient_id": "P301",
            "age": 30,
            "gender": "M",
            "problem": symptom,
            "days_suffering": 2,
            "other_diseases": [],
            "confirm_appointment": False,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["type"] == "PHYSICIAN"
    assert data["doctor"] is not None
    assert data["appointment"] is None
    assert data["disclaimer"] == "This is not a medical diagnosis."

    with TestSessionLocal() as db:
        appointments = db.execute(select(Appointment)).scalars().all()
        assert len(appointments) == 0

        logs = db.execute(select(TriageLog).where(TriageLog.patient_id == "P301")).scalars().all()
        assert len(logs) == 1
        assert logs[0].status == "SUCCESS"
        assert logs[0].source_used == "EXCEL"
        assert logs[0].route == "GENERAL"
        assert "unique_secret_phrase_123" not in (logs[0].error_message or "")


def test_confirmed_appointment_booking_and_double_booking_rejection(test_env):
    client, TestSessionLocal, _, _ = test_env

    # GP001 has 4 slots in sample excel; book all 4, then 5th must fail
    for idx in range(4):
        resp = client.post(
            "/api/chat",
            json={
                "patient_id": f"P31{idx}",
                "age": 29,
                "gender": "F",
                "problem": "Mild cold and cough",
                "days_suffering": 2,
                "other_diseases": [],
                "confirm_appointment": True,
            },
        )
        assert resp.status_code == 200
        assert resp.json()["appointment"]["booked"] is True

    # 5th attempt should fail and log FAILED
    resp_fail = client.post(
        "/api/chat",
        json={
            "patient_id": "P314",
            "age": 29,
            "gender": "F",
            "problem": "Mild cold and cough",
            "days_suffering": 2,
            "other_diseases": [],
            "confirm_appointment": True,
        },
    )
    assert resp_fail.status_code == 200
    assert resp_fail.json()["appointment"]["booked"] is False

    with TestSessionLocal() as db:
        # Direct IntegrityError test on specific slot double booking
        svc = AppointmentService(db)
        dup = svc.book_specific_slot(
            patient_id="P999",
            doctor_id="GP001",
            doctor_name="Dr. Ananya Sharma",
            doctor_type="GENERAL",
            slot="09:00 AM",
        )
        assert dup.booked is False
        assert "already booked" in dup.message.lower()

        failed_logs = (
            db.execute(select(TriageLog).where(TriageLog.patient_id == "P314")).scalars().all()
        )
        assert len(failed_logs) == 1
        assert failed_logs[0].status == "FAILED"


def test_emergency_request_logged_and_zero_sources(test_env):
    client, TestSessionLocal, _, _ = test_env
    resp = client.post(
        "/api/chat",
        json={
            "patient_id": "P320",
            "age": 58,
            "gender": "M",
            "problem": "Severe chest pain and difficulty breathing",
            "days_suffering": 0,
            "other_diseases": ["hypertension"],
            "confirm_appointment": True,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["type"] == "EMERGENCY"
    assert data["priority"] == "EMERGENCY"
    assert data["doctor"] is None
    assert data["appointment"] is None

    with TestSessionLocal() as db:
        logs = db.execute(select(TriageLog).where(TriageLog.patient_id == "P320")).scalars().all()
        assert len(logs) == 1
        assert logs[0].status == "EMERGENCY"
        assert logs[0].source_used == "NONE"
        assert logs[0].doctor_id is None


def test_refer_outcome_logged_when_no_doctor_available(test_env):
    client, TestSessionLocal, _, app = test_env
    empty_gp_source = MagicMock()
    empty_gp_source.get_available_gp.return_value = None
    app.dependency_overrides[get_gp_source] = lambda: empty_gp_source

    resp = client.post(
        "/api/chat",
        json={
            "patient_id": "P330",
            "age": 25,
            "gender": "O",
            "problem": "Mild tiredness",
            "days_suffering": 2,
            "other_diseases": [],
            "confirm_appointment": False,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["type"] == "REFER"
    assert data["doctor"] is None

    with TestSessionLocal() as db:
        logs = db.execute(select(TriageLog).where(TriageLog.patient_id == "P330")).scalars().all()
        assert len(logs) == 1
        assert logs[0].status == "REFER"
        assert logs[0].source_used == "EXCEL"


def test_validation_failure_logged_without_full_symptom_text(test_env):
    client, TestSessionLocal, _, _ = test_env
    secret_symptom = "PRIVATE_SYMPTOM_DO_NOT_LOG"
    resp = client.post(
        "/api/chat",
        json={
            "patient_id": "P340",
            "age": 150,  # invalid age
            "gender": "M",
            "problem": secret_symptom,
            "days_suffering": 1,
        },
    )
    assert resp.status_code == 422

    with TestSessionLocal() as db:
        logs = db.execute(select(TriageLog).where(TriageLog.patient_id == "P340")).scalars().all()
        assert len(logs) == 1
        assert logs[0].status == "FAILED"
        assert secret_symptom not in (logs[0].error_message or "")


def test_get_logs_endpoint_requires_staff_and_filters_by_patient_id(test_env, monkeypatch):
    client, _, _, _ = test_env
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "staff_api_token", "staff-secret-token")

    client.post(
        "/api/chat",
        json={
            "patient_id": "P350",
            "age": 35,
            "gender": "F",
            "problem": "Migraine headache",
            "days_suffering": 10,
            "other_diseases": [],
            "confirm_appointment": False,
        },
    )
    client.post(
        "/api/chat",
        json={
            "patient_id": "P351",
            "age": 22,
            "gender": "M",
            "problem": "Mild cold",
            "days_suffering": 1,
            "other_diseases": [],
            "confirm_appointment": False,
        },
    )

    # Unauthenticated request must fail with 401
    assert client.get("/api/logs").status_code == 401

    # Valid staff token succeeds
    resp_filtered = client.get(
        "/api/logs",
        params={"patient_id": "P350"},
        headers={"X-Staff-Token": "staff-secret-token"},
    )
    assert resp_filtered.status_code == 200
    logs = resp_filtered.json()
    assert len(logs) == 1
    assert logs[0]["patient_id"] == "P350"
    assert logs[0]["route"] == "SPECIALIST"
    assert logs[0]["source_used"] == "DB"
    assert "problem" not in logs[0]
