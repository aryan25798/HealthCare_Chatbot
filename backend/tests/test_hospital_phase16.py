"""Phase 16 comprehensive hospital workflow, scheduling, GP Excel sync, and RBAC tests."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database.session import get_db, init_db
from app.main import create_app
from app.services.gp_sync_service import seed_general_physicians_from_excel, sync_db_to_excel
from app.services.knowledge_service import HospitalKnowledgeService
from app.services.scheduling_service import get_schedule_settings
from app.services.staff_auth_service import StaffAuthService
from app.services.tool_gateway import PolicyControlledToolGateway
from app.sources.excel_gp_source import ensure_sample_gp_excel
from scripts.seed_specialists import seed_specialists


@pytest.fixture()
def full_client(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "full_hospital.db"
    excel_file = tmp_path / "gp_doctors.xlsx"
    ensure_sample_gp_excel(excel_file)
    monkeypatch.setenv("GP_EXCEL_PATH", str(excel_file))

    from app.config import get_settings
    get_settings.cache_clear()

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
        seed_general_physicians_from_excel(db, excel_file)
        HospitalKnowledgeService(db).seed_defaults()
        get_schedule_settings(db)
        svc = StaffAuthService(db)
        svc.create_user(
            username="admin_boss",
            full_name="Chief Admin",
            password="StrongAdminPassword!1",
            role="ADMIN",
            must_change_password=True,
        )
        svc.create_user(
            username="frontdesk",
            full_name="Front Desk Receptionist",
            password="ReceptionPassword!1",
            role="RECEPTIONIST",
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
        yield client, excel_file
    get_settings.cache_clear()


def test_patient_intake_minor_guardian_and_booking_gate(full_client):
    client, _ = full_client
    p = client.post("/api/sessions", json={"mode": "personal"}).json()
    h = {"X-Patient-Session": p["session_token"]}

    # Minor without guardian rejected (422)
    bad_minor = client.post(
        "/api/patients/me",
        headers=h,
        json={"full_name": "Rohan Kumar", "age": 12, "mobile": "9876543210"},
    )
    assert bad_minor.status_code == 422

    # ToolGateway blocks booking proposal before intake is saved
    db_gen = client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        gw = PolicyControlledToolGateway(db=db, settings=Settings(), patient_id=p["patient_id"])
        prop = gw.execute(
            "propose_appointment_booking",
            {
                "doctor_id": "GP001",
                "doctor_name": "Dr. Ananya Sharma",
                "doctor_type": "GENERAL",
                "slot": "09:00 AM",
            },
        )
        assert prop["proposed"] is False
        assert prop["patient_profile_required"] is True
    finally:
        db_gen.close()

    # Valid minor intake with guardian succeeds
    ok_minor = client.post(
        "/api/patients/me",
        headers=h,
        json={
            "full_name": "Rohan Kumar",
            "age": 12,
            "mobile": "9876543210",
            "guardian_name": "Sunita Kumar",
            "guardian_relation": "Mother",
        },
    )
    assert ok_minor.status_code == 200
    assert ok_minor.json()["guardian_name"] == "Sunita Kumar"


def test_multiple_doctors_and_rejection_exclusion(full_client):
    client, _ = full_client
    db_gen = client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        gw = PolicyControlledToolGateway(db=db, settings=Settings(), patient_id="P-MULTI")
        res1 = gw.execute("search_specialists", {"specialty": "cardiology"})
        assert res1["found"] is True
        assert len(res1["doctors"]) >= 2
        first_id = res1["doctors"][0]["doctor_id"]

        # Patient rejects first doctor -> gateway returns others excluding first_id
        gw2 = PolicyControlledToolGateway(db=db, settings=Settings(), patient_id="P-MULTI")
        res2 = gw2.execute(
            "search_specialists",
            {"specialty": "cardiology", "exclude_doctor_ids": [first_id]},
        )
        assert res2["found"] is True
        assert all(d["doctor_id"] != first_id for d in res2["doctors"])
    finally:
        db_gen.close()


def test_30_day_scheduling_holidays_leaves_holds_and_idempotency(full_client):
    client, _ = full_client
    admin_tok = client.post(
        "/api/staff/login",
        json={"username": "admin_boss", "password": "StrongAdminPassword!1"},
    ).json()["token"]
    ah = {"X-Staff-Token": admin_tok}

    tomorrow = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
    day_30 = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()
    day_31 = (datetime.now(timezone.utc).date() + timedelta(days=31)).isoformat()

    # Within 30 days succeeds; 31 days rejected
    av_30 = client.get(f"/api/doctors/SPECIALIST/SP001/availability?date={day_30}")
    assert av_30.status_code == 200
    av_31 = client.get(f"/api/doctors/SPECIALIST/SP001/availability?date={day_31}")
    assert av_31.status_code == 200
    assert av_31.json()["available"] is False

    # Holiday blocks all slots on tomorrow
    hol = client.post(
        "/api/admin/holidays",
        headers=ah,
        json={"holiday_date": tomorrow, "branch": "ALL", "name": "Hospital Foundation Day"},
    )
    assert hol.status_code == 200
    av_hol = client.get(f"/api/doctors/SPECIALIST/SP001/availability?date={tomorrow}")
    assert av_hol.json()["available"] is False
    assert "Holiday" in av_hol.json()["reason"]
    client.delete(f"/api/admin/holidays/{hol.json()['id']}", headers=ah)

    # Patient 1 holds and books a slot on day_30 with idempotency_key
    p1 = client.post("/api/sessions", json={"mode": "personal"}).json()
    p2 = client.post("/api/sessions", json={"mode": "personal"}).json()
    h1 = {"X-Patient-Session": p1["session_token"]}
    h2 = {"X-Patient-Session": p2["session_token"]}

    slots = client.get(f"/api/doctors/SPECIALIST/SP001/availability?date={day_30}").json()["slots"]
    if not slots:
        # In case day_30 is Sunday (doctor off), pick day_29
        day_30 = (datetime.now(timezone.utc).date() + timedelta(days=29)).isoformat()
        slots = client.get(f"/api/doctors/SPECIALIST/SP001/availability?date={day_30}").json()["slots"]
    target_slot = slots[0]

    hold1 = client.post(
        "/api/slots/hold",
        headers=h1,
        json={"doctor_id": "SP001", "doctor_type": "SPECIALIST", "appointment_date": day_30, "slot": target_slot},
    )
    assert hold1.json()["held"] is True

    hold2 = client.post(
        "/api/slots/hold",
        headers=h2,
        json={"doctor_id": "SP001", "doctor_type": "SPECIALIST", "appointment_date": day_30, "slot": target_slot},
    )
    assert hold2.json()["held"] is False

    # Confirm with idempotency key twice -> returns same booking_ref without duplicate
    idem_key = "idem-test-123"
    c1 = client.post(
        "/api/appointments/confirm",
        headers=h1,
        json={
            "doctor_id": "SP001",
            "doctor_type": "SPECIALIST",
            "appointment_date": day_30,
            "slot": target_slot,
            "idempotency_key": idem_key,
        },
    ).json()
    c2 = client.post(
        "/api/appointments/confirm",
        headers=h1,
        json={
            "doctor_id": "SP001",
            "doctor_type": "SPECIALIST",
            "appointment_date": day_30,
            "slot": target_slot,
            "idempotency_key": idem_key,
        },
    ).json()
    assert c1["booked"] is True
    assert c1["booking_ref"] == c2["booking_ref"]

    # Marking doctor leave surfaces affected appointment
    lv = client.post(
        "/api/admin/leaves",
        headers=ah,
        json={
            "doctor_id": "SP001",
            "doctor_type": "SPECIALIST",
            "start_date": day_30,
            "end_date": day_30,
            "reason": "Medical Conference",
        },
    )
    assert lv.status_code == 200
    assert len(lv.json()["affected_appointments"]) == 1

    # Notification inbox recorded IN_APP DELIVERED
    notifs = client.get("/api/notifications/me", headers=h1).json()
    assert len(notifs) >= 1
    assert notifs[0]["delivery_status"] == "DELIVERED"


def test_gp_db_excel_sync_and_failure_handling(full_client):
    client, excel_file = full_client
    admin_tok = client.post(
        "/api/staff/login",
        json={"username": "admin_boss", "password": "StrongAdminPassword!1"},
    ).json()["token"]
    ah = {"X-Staff-Token": admin_tok}

    # Add GP101 via Admin API -> saved to DB + synced to Excel
    created = client.post(
        "/api/admin/gps",
        headers=ah,
        json={
            "doctor_id": "GP101",
            "name": "Dr. Meera Krishnan",
            "qualification": "MBBS, MD",
            "branch": "North Wing",
            "consultation_fee": 550,
            "description": "Senior family physician.",
        },
    )
    assert created.status_code == 200
    assert created.json()["excel_sync"]["synced"] is True

    rec = client.get("/api/admin/gps/reconcile", headers=ah).json()
    assert rec["in_sync"] is True
    assert rec["db_count"] >= 101

    exp = client.get("/api/admin/gps/export", headers=ah)
    assert exp.status_code == 200
    assert len(exp.content) > 1000

    # Simulate sync failure (passing a directory path as target file)
    db_gen = client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        fail_res = sync_db_to_excel(db, excel_file.parent, triggered_by="test")
        assert fail_res["synced"] is False
        assert "failed" in fail_res["error"].lower()
    finally:
        db_gen.close()


def test_argon2_password_rotation_and_receptionist_rbac(full_client):
    client, _ = full_client

    # Admin first login flags must_change_password
    login1 = client.post(
        "/api/staff/login",
        json={"username": "admin_boss", "password": "StrongAdminPassword!1"},
    ).json()
    assert login1["must_change_password"] is True

    # Rotate password
    rot = client.post(
        "/api/staff/change-password",
        headers={"X-Staff-Token": login1["token"]},
        json={"current_password": "StrongAdminPassword!1", "new_password": "RotatedAdminPassword!99"},
    )
    assert rot.status_code == 200
    assert rot.json()["must_change_password"] is False

    # Receptionist can view dashboard, appointments, patients, reports — NOT admin/staff or admin/gps
    rec_tok = client.post(
        "/api/staff/login",
        json={"username": "frontdesk", "password": "ReceptionPassword!1"},
    ).json()["token"]
    rh = {"X-Staff-Token": rec_tok}
    assert client.get("/api/admin/dashboard", headers=rh).status_code == 200
    assert client.get("/api/admin/appointments", headers=rh).status_code == 200
    assert client.get("/api/admin/patients", headers=rh).status_code == 200
    assert client.get("/api/admin/reports/summary", headers=rh).status_code == 200
    assert client.get("/api/admin/staff", headers=rh).status_code == 403
    assert client.get("/api/admin/gps", headers=rh).status_code == 403
