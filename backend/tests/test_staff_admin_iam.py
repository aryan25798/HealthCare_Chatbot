"""Stage 1 IAM, RBAC, lockout, Admin CRUD, and AI telemetry tests."""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.session import Base, get_db, init_db
from app.main import create_app
from app.services.staff_auth_service import StaffAuthService
from app.sources.excel_gp_source import ensure_sample_gp_excel


@pytest.fixture()
def iam_client(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "iam_test.db"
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


def test_staff_and_admin_rbac_enforcement(iam_client):
    # Login as STAFF
    staff_login = iam_client.post(
        "/api/staff/login",
        json={"username": "nurse_staff", "password": "StaffStrongPassword!1"},
    )
    assert staff_login.status_code == 200
    staff_tok = staff_login.json()["token"]
    assert staff_login.json()["role"] == "STAFF"

    # STAFF can read /api/logs
    assert iam_client.get("/api/logs", headers={"X-Staff-Token": staff_tok}).status_code == 200

    # STAFF cannot access /api/admin/* (403)
    assert (
        iam_client.get("/api/admin/staff", headers={"X-Staff-Token": staff_tok}).status_code
        == 403
    )
    assert (
        iam_client.get("/api/admin/specialists", headers={"X-Staff-Token": staff_tok}).status_code
        == 403
    )

    # Login as ADMIN
    admin_login = iam_client.post(
        "/api/staff/login",
        json={"username": "admin_user", "password": "AdminStrongPassword!1"},
    )
    assert admin_login.status_code == 200
    admin_tok = admin_login.json()["token"]
    assert admin_login.json()["role"] == "ADMIN"

    # ADMIN can create & toggle specialist
    created_sp = iam_client.post(
        "/api/admin/specialists",
        headers={"X-Staff-Token": admin_tok},
        json={
            "name": "Dr. New Cardiologist",
            "specialty": "cardiology",
            "description": "Board certified cardiologist.",
            "available_slots": ["09:00 AM", "11:00 AM"],
        },
    )
    assert created_sp.status_code == 200
    sp_id = created_sp.json()["id"]

    toggled = iam_client.patch(
        f"/api/admin/specialists/{sp_id}/toggle",
        headers={"X-Staff-Token": admin_tok},
    )
    assert toggled.status_code == 200
    assert toggled.json()["active"] is False

    # ADMIN can list AI usage and run session cleanup
    assert (
        iam_client.get("/api/admin/ai-usage", headers={"X-Staff-Token": admin_tok}).status_code
        == 200
    )
    cleanup = iam_client.post(
        "/api/admin/maintenance/cleanup",
        headers={"X-Staff-Token": admin_tok},
    )
    assert cleanup.status_code == 200

    # Logout invalidates session
    assert (
        iam_client.post("/api/staff/logout", headers={"X-Staff-Token": admin_tok}).status_code
        == 200
    )
    assert (
        iam_client.get("/api/admin/staff", headers={"X-Staff-Token": admin_tok}).status_code
        == 401
    )


def test_staff_account_lockout_after_5_failed_logins(iam_client):
    for _ in range(5):
        resp = iam_client.post(
            "/api/staff/login",
            json={"username": "nurse_staff", "password": "WrongPassword!"},
        )
        assert resp.status_code == 401

    # 6th attempt even with right password is locked (429)
    locked = iam_client.post(
        "/api/staff/login",
        json={"username": "nurse_staff", "password": "StaffStrongPassword!1"},
    )
    assert locked.status_code == 429


def test_retention_purge_endpoint_and_service(iam_client):
    from datetime import datetime, timedelta, timezone
    from app.models.conversation import ConversationMessage
    from app.models.triage_log import TriageLog

    old_ts = datetime.now(timezone.utc) - timedelta(days=120)
    fresh_ts = datetime.now(timezone.utc) - timedelta(days=5)

    db_gen = iam_client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        db.add(ConversationMessage(patient_id="P-OLD", role="user", content="old msg", created_at=old_ts))
        db.add(ConversationMessage(patient_id="P-FRESH", role="user", content="fresh msg", created_at=fresh_ts))
        db.add(TriageLog(patient_id="P-OLD", route="GENERAL", priority="NORMAL", source_used="EXCEL", status="OK", duration_ms=10, timestamp=old_ts))
        db.add(TriageLog(patient_id="P-FRESH", route="GENERAL", priority="NORMAL", source_used="EXCEL", status="OK", duration_ms=10, timestamp=fresh_ts))
        db.commit()
    finally:
        db_gen.close()

    staff_tok = iam_client.post(
        "/api/staff/login",
        json={"username": "nurse_staff", "password": "StaffStrongPassword!1"},
    ).json()["token"]
    assert (
        iam_client.post("/api/admin/retention/run", headers={"X-Staff-Token": staff_tok}).status_code
        == 403
    )

    admin_tok = iam_client.post(
        "/api/staff/login",
        json={"username": "admin_user", "password": "AdminStrongPassword!1"},
    ).json()["token"]
    res = iam_client.post(
        "/api/admin/retention/run?retention_days=90",
        headers={"X-Staff-Token": admin_tok},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["conversation_messages_deleted"] >= 1
    assert body["triage_logs_deleted"] >= 1

    db_gen2 = iam_client.app.dependency_overrides[get_db]()
    db2 = next(db_gen2)
    try:
        remaining_msgs = db2.query(ConversationMessage).all()
        remaining_logs = db2.query(TriageLog).all()
        assert any(m.patient_id == "P-FRESH" for m in remaining_msgs)
        assert not any(m.patient_id == "P-OLD" for m in remaining_msgs)
        assert any(l.patient_id == "P-FRESH" for l in remaining_logs)
        assert not any(l.patient_id == "P-OLD" for l in remaining_logs)
    finally:
        db_gen2.close()
