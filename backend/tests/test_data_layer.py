"""Phase 2 tests: Pydantic schemas, SQLite initialization, Excel GP source, and Specialist seeding."""

from pathlib import Path
import openpyxl
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.main import app
from app.models.specialist import Specialist
from app.schemas.triage import ChatRequest
from app.sources.db_specialist_source import DbSpecialistSource
from app.sources.excel_gp_source import EXCEL_HEADERS, ExcelGpSource, ensure_sample_gp_excel
from scripts.seed_specialists import SEED_SPECIALISTS, seed_specialists


def test_chat_request_valid():
    req = ChatRequest(
        patient_id="P101",
        age=34,
        gender="M",
        problem="I have been experiencing headaches",
        days_suffering=3,
        other_diseases=["diabetes"],
        confirm_appointment=False,
    )
    assert req.patient_id == "P101"
    assert req.age == 34
    assert req.gender == "M"


@pytest.mark.parametrize(
    "payload",
    [
        {"patient_id": "", "age": 30, "gender": "M", "problem": "fever", "days_suffering": 1},
        {"patient_id": "   ", "age": 30, "gender": "M", "problem": "fever", "days_suffering": 1},
        {"patient_id": "P1", "age": -1, "gender": "M", "problem": "fever", "days_suffering": 1},
        {"patient_id": "P1", "age": 121, "gender": "M", "problem": "fever", "days_suffering": 1},
        {"patient_id": "P1", "age": 30, "gender": "X", "problem": "fever", "days_suffering": 1},
        {"patient_id": "P1", "age": 30, "gender": "M", "problem": "", "days_suffering": 1},
        {"patient_id": "P1", "age": 30, "gender": "M", "problem": "a" * 1001, "days_suffering": 1},
        {"patient_id": "P1", "age": 30, "gender": "M", "problem": "fever", "days_suffering": -2},
    ],
)
def test_chat_request_invalid_validation(payload):
    with pytest.raises(ValidationError):
        ChatRequest(**payload)


def test_sqlite_tables_created(tmp_path: Path):
    db_file = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"specialists", "appointments", "triage_log"}.issubset(tables)


def test_excel_gp_source_generates_sample_and_reads(tmp_path: Path):
    excel_file = tmp_path / "gp_doctors.xlsx"
    assert not excel_file.exists()

    source = ExcelGpSource(excel_file)
    gp = source.get_available_gp()
    assert excel_file.exists()
    assert gp is not None
    assert gp.source == "EXCEL"
    assert gp.doctor_id == "GP001"
    assert len(gp.available_slots) > 0

    wb = openpyxl.load_workbook(excel_file, read_only=True)
    try:
        rows = list(wb.active.iter_rows(values_only=True))
        assert list(rows[0]) == EXCEL_HEADERS
        assert len(rows) == 101  # header + 100 GPs
    finally:
        wb.close()


def test_seed_specialists_and_db_source(tmp_path: Path):
    db_file = tmp_path / "specialists.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with SessionLocal() as db:
        inserted = seed_specialists(db)
        assert inserted == len(SEED_SPECIALISTS) == 100
        # Idempotent second run
        assert seed_specialists(db) == 0

        source = DbSpecialistSource(db)
        cardio = source.get_specialist_by_specialty("cardiology")
        assert cardio is not None
        assert cardio.source == "DB"
        assert cardio.qualification_or_specialty == "cardiology"

        ent = source.get_specialist_by_specialty("ent")
        assert ent is not None
        assert ent.qualification_or_specialty == "ENT"


def test_health_endpoint():
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert "llm_enabled" in body
