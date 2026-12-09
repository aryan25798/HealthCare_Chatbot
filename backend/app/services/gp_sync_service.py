"""Reliable DB-first General Physician synchronization with gp_doctors.xlsx."""

from datetime import datetime, timezone
from io import BytesIO
import os
from pathlib import Path
import shutil
import threading
from typing import Any, Optional
import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.doctor import ExcelSyncLog, GeneralPhysician
from app.sources.excel_gp_source import EXCEL_HEADERS, ensure_sample_gp_excel

_EXCEL_WRITE_LOCK = threading.Lock()


def seed_general_physicians_from_excel(db: Session, excel_path: str | Path) -> int:
    """Seed GeneralPhysician DB table from gp_doctors.xlsx if DB table is empty."""
    existing = db.execute(select(GeneralPhysician.id).limit(1)).first()
    if existing is not None:
        return 0

    path = ensure_sample_gp_excel(Path(excel_path))
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    inserted = 0
    try:
        rows = list(wb.active.iter_rows(values_only=True))
        if not rows:
            return 0
        headers = [str(c).strip() if c is not None else "" for c in rows[0]]
        idx = {n: i for i, n in enumerate(headers)}
        if not set(EXCEL_HEADERS).issubset(idx.keys()):
            return 0
        now = datetime.now(timezone.utc)
        for row in rows[1:]:
            if not row or all(c is None for c in row):
                continue
            doc_id = str(row[idx["doctor_id"]] or "").strip()
            if not doc_id:
                continue
            active_val = row[idx["active"]]
            is_active = active_val is True or str(active_val).strip().lower() in {"true", "1", "yes"}
            db.add(
                GeneralPhysician(
                    doctor_id=doc_id,
                    name=str(row[idx["name"]] or "").strip(),
                    qualification=str(row[idx["qualification"]] or "").strip(),
                    available_days=str(row[idx["available_days"]] or "Mon-Sat").strip(),
                    slot_times=str(row[idx["slot_times"]] or "09:00 AM, 11:30 AM, 04:00 PM").strip(),
                    description=str(row[idx["description"]] or "").strip(),
                    active=is_active,
                    sync_version=1,
                    last_synced_at=now,
                )
            )
            inserted += 1
        if inserted > 0:
            db.add(
                ExcelSyncLog(
                    operation="SEED",
                    status="SUCCESS",
                    records_processed=inserted,
                    triggered_by="startup",
                )
            )
        db.commit()
        return inserted
    finally:
        wb.close()


def _create_backup(excel_path: Path) -> Optional[str]:
    if not excel_path.exists():
        return None
    backup_dir = excel_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_file = backup_dir / f"{excel_path.stem}_{ts}{excel_path.suffix}"
    shutil.copy2(excel_path, backup_file)
    return str(backup_file)


def sync_db_to_excel(
    db: Session,
    excel_path: str | Path,
    triggered_by: str = "system",
) -> dict[str, Any]:
    """Write all GeneralPhysician DB rows atomically to gp_doctors.xlsx with backup & audit log."""
    path = Path(excel_path)
    rows = list(
        db.execute(select(GeneralPhysician).order_by(GeneralPhysician.doctor_id.asc())).scalars().all()
    )
    backup_path: Optional[str] = None
    with _EXCEL_WRITE_LOCK:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            backup_path = _create_backup(path)
            tmp_path = path.with_suffix(".xlsx.tmp")

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "GP_Doctors"
            ws.append(EXCEL_HEADERS)
            for gp in rows:
                ws.append([
                    gp.doctor_id,
                    gp.name,
                    gp.qualification,
                    gp.available_days,
                    gp.slot_times,
                    gp.description,
                    bool(gp.active),
                ])
            wb.save(tmp_path)
            wb.close()
            os.replace(tmp_path, path)

            now = datetime.now(timezone.utc)
            for gp in rows:
                gp.last_synced_at = now
            db.add(
                ExcelSyncLog(
                    operation="SYNC",
                    status="SUCCESS",
                    records_processed=len(rows),
                    triggered_by=triggered_by,
                    backup_path=backup_path,
                )
            )
            db.commit()
            return {"synced": True, "records_processed": len(rows), "backup_path": backup_path}
        except Exception as exc:
            db.add(
                ExcelSyncLog(
                    operation="SYNC",
                    status="FAILED",
                    records_processed=0,
                    error_message=f"{type(exc).__name__}: {exc}",
                    triggered_by=triggered_by,
                    backup_path=backup_path,
                )
            )
            db.commit()
            return {
                "synced": False,
                "records_processed": 0,
                "error": f"Excel synchronization failed ({type(exc).__name__}). DB record was saved; retry sync.",
            }


def export_gp_excel_bytes(db: Session, triggered_by: str = "admin") -> bytes:
    """Generate a downloadable .xlsx workbook from GeneralPhysician DB records."""
    rows = list(
        db.execute(select(GeneralPhysician).order_by(GeneralPhysician.doctor_id.asc())).scalars().all()
    )
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "GP_Doctors"
    ws.append(EXCEL_HEADERS)
    for gp in rows:
        ws.append([
            gp.doctor_id,
            gp.name,
            gp.qualification,
            gp.available_days,
            gp.slot_times,
            gp.description,
            bool(gp.active),
        ])
    buf = BytesIO()
    wb.save(buf)
    wb.close()
    db.add(
        ExcelSyncLog(
            operation="EXPORT",
            status="SUCCESS",
            records_processed=len(rows),
            triggered_by=triggered_by,
        )
    )
    db.commit()
    return buf.getvalue()


def import_gp_excel_bytes(
    db: Session,
    content: bytes,
    excel_path: str | Path,
    triggered_by: str = "admin",
) -> dict[str, Any]:
    """Validate and upsert General Physicians from an uploaded .xlsx file into DB, then sync."""
    wb = openpyxl.load_workbook(BytesIO(content), read_only=True, data_only=True)
    created = 0
    updated = 0
    try:
        rows = list(wb.active.iter_rows(values_only=True))
        if not rows:
            raise ValueError("Uploaded Excel workbook is empty.")
        headers = [str(c).strip() if c is not None else "" for c in rows[0]]
        idx = {n: i for i, n in enumerate(headers)}
        if not set(EXCEL_HEADERS).issubset(idx.keys()):
            raise ValueError(f"Missing required headers: {', '.join(EXCEL_HEADERS)}")

        seen_ids: set[str] = set()
        for row in rows[1:]:
            if not row or all(c is None for c in row):
                continue
            doc_id = str(row[idx["doctor_id"]] or "").strip()
            name = str(row[idx["name"]] or "").strip()
            if not doc_id or not name:
                continue
            if doc_id in seen_ids:
                raise ValueError(f"Duplicate doctor_id '{doc_id}' in uploaded workbook.")
            seen_ids.add(doc_id)

            active_val = row[idx["active"]]
            is_active = active_val is True or str(active_val).strip().lower() in {"true", "1", "yes"}
            existing = db.execute(
                select(GeneralPhysician).where(GeneralPhysician.doctor_id == doc_id)
            ).scalars().first()
            if existing is None:
                db.add(
                    GeneralPhysician(
                        doctor_id=doc_id,
                        name=name,
                        qualification=str(row[idx["qualification"]] or "MBBS").strip(),
                        available_days=str(row[idx["available_days"]] or "Mon-Sat").strip(),
                        slot_times=str(row[idx["slot_times"]] or "09:00 AM, 11:30 AM, 04:00 PM").strip(),
                        description=str(row[idx["description"]] or "General Physician").strip(),
                        active=is_active,
                        sync_version=1,
                    )
                )
                created += 1
            else:
                existing.name = name
                existing.qualification = str(row[idx["qualification"]] or existing.qualification).strip()
                existing.available_days = str(row[idx["available_days"]] or existing.available_days).strip()
                existing.slot_times = str(row[idx["slot_times"]] or existing.slot_times).strip()
                existing.description = str(row[idx["description"]] or existing.description).strip()
                existing.active = is_active
                existing.sync_version += 1
                updated += 1

        db.commit()
    except Exception as exc:
        db.rollback()
        db.add(
            ExcelSyncLog(
                operation="IMPORT",
                status="FAILED",
                records_processed=0,
                error_message=str(exc),
                triggered_by=triggered_by,
            )
        )
        db.commit()
        raise
    finally:
        wb.close()

    sync_res = sync_db_to_excel(db, excel_path, triggered_by=triggered_by)
    db.add(
        ExcelSyncLog(
            operation="IMPORT",
            status="SUCCESS" if sync_res["synced"] else "PARTIAL",
            records_processed=created + updated,
            error_message=sync_res.get("error"),
            triggered_by=triggered_by,
        )
    )
    db.commit()
    return {"created": created, "updated": updated, "synced": sync_res["synced"], "sync_error": sync_res.get("error")}


def get_reconciliation_report(db: Session, excel_path: str | Path) -> dict[str, Any]:
    """Compare DB GeneralPhysicians against gp_doctors.xlsx without mutating either."""
    db_rows = {
        gp.doctor_id: gp
        for gp in db.execute(select(GeneralPhysician)).scalars().all()
    }
    path = Path(excel_path)
    excel_ids: set[str] = set()
    excel_error: Optional[str] = None
    if path.exists():
        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            rows = list(wb.active.iter_rows(values_only=True))
            if rows:
                headers = [str(c).strip() if c is not None else "" for c in rows[0]]
                idx = {n: i for i, n in enumerate(headers)}
                if "doctor_id" in idx:
                    for row in rows[1:]:
                        if row and row[idx["doctor_id"]]:
                            excel_ids.add(str(row[idx["doctor_id"]]).strip())
            wb.close()
        except Exception as exc:
            excel_error = str(exc)
    else:
        excel_error = "Excel file missing."

    db_ids = set(db_rows.keys())
    last_log = db.execute(
        select(ExcelSyncLog).order_by(ExcelSyncLog.id.desc()).limit(1)
    ).scalars().first()
    return {
        "db_count": len(db_ids),
        "excel_count": len(excel_ids),
        "only_in_db": sorted(db_ids - excel_ids),
        "only_in_excel": sorted(excel_ids - db_ids),
        "in_sync": (db_ids == excel_ids) and excel_error is None,
        "excel_error": excel_error,
        "last_sync": {
            "operation": last_log.operation,
            "status": last_log.status,
            "records_processed": last_log.records_processed,
            "error_message": last_log.error_message,
            "created_at": last_log.created_at.isoformat(),
        }
        if last_log
        else None,
    }
