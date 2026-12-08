"""Tests for the policy-enforced MCP server tools."""

from pathlib import Path
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import mcp_server
from app.database.session import Base
from app.sources.excel_gp_source import ensure_sample_gp_excel
from scripts.seed_specialists import seed_specialists


@pytest.fixture()
def isolated_mcp_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "mcp_test.db"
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

    class FakeSettings:
        gp_excel_path = str(excel_file)
        ai_provider = "openai"
        openai_api_key = ""
        openai_model = "gpt-4o-mini"
        gemini_api_key = ""
        gemini_model = "gemini-2.5-flash"
        llm_enabled = False
        openai_timeout_seconds = 15.0
        is_openai_configured = False
        is_gemini_configured = False
        is_any_llm_configured = False
        mcp_auth_token = ""
        staff_api_token = "mcp-staff-secret"
        emergency_number = "112"
        ambulance_number = "108"

    monkeypatch.setattr(mcp_server, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(mcp_server, "get_settings", lambda: FakeSettings())
    monkeypatch.setattr(mcp_server, "init_db", lambda: None)


def test_mcp_triage_and_one_source_lookup(isolated_mcp_env):
    em = mcp_server.triage_symptom_check(
        age=55, gender="M", problem="Severe chest pain", days_suffering=0
    )
    assert em["route"] == "EMERGENCY"

    em_disp = mcp_server.lookup_doctor_by_route(route="EMERGENCY")
    assert em_disp["source_used"] == "NONE"
    assert em_disp["doctor"] is None

    gp_disp = mcp_server.lookup_doctor_by_route(route="GENERAL")
    assert gp_disp["source_used"] == "EXCEL"
    assert gp_disp["doctor"]["doctor_id"] == "GP001"

    sp_disp = mcp_server.lookup_doctor_by_route(route="SPECIALIST", specialty="cardiology")
    assert sp_disp["source_used"] == "DB"
    assert sp_disp["doctor"]["qualification_or_specialty"] == "cardiology"


def test_mcp_readonly_sources_and_confirmed_booking_gate(isolated_mcp_env):
    gps = mcp_server.list_gp_doctors_readonly()
    assert len(gps) == 100

    specs = mcp_server.list_specialists_readonly(specialty="neurology")
    assert len(specs) >= 14
    assert specs[0]["specialty"] == "neurology"

    # Unconfirmed booking must be rejected
    rejected = mcp_server.book_appointment_confirmed(
        patient_id="P-MCP-1",
        doctor_id="GP001",
        doctor_type="GENERAL",
        confirm_appointment=False,
    )
    assert rejected["booked"] is False
    assert "confirmation required" in rejected["message"].lower()

    # Confirmed booking succeeds
    booked = mcp_server.book_appointment_confirmed(
        patient_id="P-MCP-1",
        doctor_id="GP001",
        doctor_type="GENERAL",
        confirm_appointment=True,
    )
    assert booked["booked"] is True
    assert booked["slot"] == "09:00 AM"


def test_mcp_auth_token_and_staff_logs_enforcement(isolated_mcp_env, monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "get_settings",
        lambda: type(
            "S",
            (),
            {
                "mcp_auth_token": "mcp-secret-123",
                "staff_api_token": "staff-secret-456",
            },
        )(),
    )
    with pytest.raises(PermissionError):
        mcp_server.list_gp_doctors_readonly(auth_token="wrong-token")

    with pytest.raises(PermissionError):
        mcp_server.get_audit_logs_readonly(auth_token="mcp-secret-123", staff_token="wrong")
