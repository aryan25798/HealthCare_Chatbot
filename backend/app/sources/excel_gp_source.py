"""Excel-backed General Physician data source."""

from pathlib import Path
from typing import Optional
import openpyxl

from app.schemas.triage import DoctorCandidate


EXCEL_HEADERS = [
    "doctor_id",
    "name",
    "qualification",
    "available_days",
    "slot_times",
    "description",
    "active",
]

_FIRST_NAMES = [
    "Ananya", "Rajesh", "Meera", "Vikram", "Kavita", "Aarav", "Priya", "Suresh", "Divya", "Nikhil",
    "Pooja", "Arjun", "Sneha", "Rohan", "Neha", "Karan", "Ritika", "Siddharth", "Shreya", "Manish",
    "Nandini", "Aditya", "Tanvi", "Deepak", "Swati", "Gaurav", "Isha", "Varun", "Komal", "Pranav",
    "Roshni", "Harsh", "Pallavi", "Abhishek", "Bhavna", "Tarun", "Juhi", "Vivek", "Sonal", "Mayank",
    "Kirti", "Nitin", "Radhika", "Sanjay", "Alka", "Mohit", "Preeti", "Rakesh", "Sunita", "Ashish",
]

_LAST_NAMES = [
    "Sharma", "Verma", "Nair", "Patel", "Rao", "Kulkarni", "Iyer", "Deshmukh", "Menon", "Joshi",
    "Gupta", "Singh", "Mehta", "Malhotra", "Bose", "Chatterjee", "Kapoor", "Bhat", "Shetty", "Reddy",
]

_QUALIFICATIONS = [
    "MBBS",
    "MBBS, MD (General Medicine)",
    "MBBS, DNB (Family Medicine)",
    "MBBS, PGDGM",
]

_DAYS_SCHEDULES = [
    "Mon-Sat",
    "Mon-Fri",
    "Tue-Sun",
    "Mon, Wed, Fri, Sat",
    "Tue-Sat",
]

_SLOT_SETS = [
    "09:00 AM,10:00 AM,11:30 AM,04:00 PM",
    "09:30 AM,11:00 AM,02:30 PM,05:00 PM",
    "10:00 AM,12:00 PM,03:00 PM,06:00 PM",
    "08:30 AM,10:30 AM,01:00 PM,04:30 PM",
    "11:00 AM,01:30 PM,03:30 PM,05:30 PM",
]

_GP_DESCRIPTIONS = [
    "Primary care physician for acute fevers, infections, and routine consultations.",
    "General practitioner experienced in chronic disease follow-up and respiratory care.",
    "Family medicine physician handling preventive care and general health concerns.",
    "General physician for viral illnesses, minor injuries, and metabolic checkups.",
    "General practitioner focusing on adult and geriatric primary healthcare.",
]


def _build_100_sample_gps() -> list[list[object]]:
    rows: list[list[object]] = []
    for i in range(100):
        first = _FIRST_NAMES[i % len(_FIRST_NAMES)]
        last = _LAST_NAMES[(i * 3 + i // len(_FIRST_NAMES)) % len(_LAST_NAMES)]
        rows.append(
            [
                f"GP{i + 1:03d}",
                f"Dr. {first} {last}",
                _QUALIFICATIONS[i % len(_QUALIFICATIONS)],
                _DAYS_SCHEDULES[i % len(_DAYS_SCHEDULES)],
                _SLOT_SETS[i % len(_SLOT_SETS)],
                _GP_DESCRIPTIONS[i % len(_GP_DESCRIPTIONS)],
                True,
            ]
        )
    return rows


SAMPLE_GPS = _build_100_sample_gps()


def ensure_sample_gp_excel(excel_path: str | Path, overwrite: bool = False) -> Path:
    """Create the sample GP Excel workbook with 100 GPs if missing (or when overwrite=True)."""
    excel_path = Path(excel_path)
    if excel_path.exists() and not overwrite:
        return excel_path

    excel_path.parent.mkdir(parents=True, exist_ok=True)
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "GP_Doctors"
    sheet.append(EXCEL_HEADERS)
    for row in SAMPLE_GPS:
        sheet.append(row)
    workbook.save(excel_path)
    workbook.close()
    return excel_path


class ExcelGpSource:
    """Reads General Physician records exclusively from the local Excel file."""

    def __init__(self, excel_path: str | Path) -> None:
        self.excel_path = Path(excel_path)

    def get_available_gp(self) -> Optional[DoctorCandidate]:
        """Return the first active GP doctor from the Excel sheet, or None."""
        ensure_sample_gp_excel(self.excel_path)
        workbook = openpyxl.load_workbook(self.excel_path, read_only=True, data_only=True)
        try:
            sheet = workbook.active
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                return None

            headers = [str(col).strip() if col is not None else "" for col in rows[0]]
            idx = {name: pos for pos, name in enumerate(headers)}
            required = set(EXCEL_HEADERS)
            if not required.issubset(idx.keys()):
                return None

            for row in rows[1:]:
                if not row or all(cell is None for cell in row):
                    continue
                active_val = row[idx["active"]]
                is_active = (
                    active_val is True
                    or str(active_val).strip().lower() in {"true", "1", "yes"}
                )
                if not is_active:
                    continue

                raw_slots = str(row[idx["slot_times"]] or "")
                slots = [s.strip() for s in raw_slots.split(",") if s.strip()]
                return DoctorCandidate(
                    doctor_id=str(row[idx["doctor_id"]]).strip(),
                    name=str(row[idx["name"]]).strip(),
                    qualification_or_specialty=str(row[idx["qualification"]]).strip(),
                    description=str(row[idx["description"]]).strip(),
                    available_slots=slots,
                    source="EXCEL",
                )
            return None
        finally:
            workbook.close()
