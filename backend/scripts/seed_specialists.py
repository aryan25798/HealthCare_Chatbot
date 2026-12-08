"""Seed script populating 100 specialists across all supported specialties."""

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database.session import SessionLocal, init_db  # noqa: E402
from app.models.specialist import Specialist  # noqa: E402


_SPECIALTY_META = [
    (
        "cardiology",
        [
            "Senior cardiologist specializing in chest discomfort, hypertension, and cardiac risk assessment.",
            "Preventive cardiologist focusing on palpitations, arrhythmias, and lipid management.",
        ],
    ),
    (
        "dermatology",
        [
            "Consultant dermatologist for skin rashes, eczema, allergic dermatitis, and chronic skin conditions.",
            "Dermatology specialist managing psoriasis, acne, urticaria, and fungal skin infections.",
        ],
    ),
    (
        "orthopedics",
        [
            "Orthopedic surgeon managing joint pain, fractures, back pain, and sports injuries.",
            "Musculoskeletal specialist treating arthritis, sciatica, ligament sprains, and bone health.",
        ],
    ),
    (
        "neurology",
        [
            "Neurologist treating migraines, chronic headaches, neuropathy, and dizziness.",
            "Neurology consultant specializing in vertigo, nerve pain, tremors, and headache disorders.",
        ],
    ),
    (
        "ENT",
        [
            "Otolaryngologist for ear infections, sinusitis, hearing issues, and throat disorders.",
            "ENT specialist managing tinnitus, nasal obstruction, tonsillitis, and voice disorders.",
        ],
    ),
    (
        "gastroenterology",
        [
            "Gastroenterologist managing acid reflux, abdominal pain, gastritis, and digestive disorders.",
            "Digestive health specialist treating chronic acidity, ulcers, IBS, and liver concerns.",
        ],
    ),
    (
        "pediatrics",
        [
            "Pediatrician providing acute and preventive healthcare for infants and children under 12.",
            "Child health specialist managing pediatric fevers, nutrition, immunization, and growth.",
        ],
    ),
]

_FIRST_NAMES = [
    "Arvind", "Priya", "Rohan", "Sneha", "Karan", "Nandini", "Aditya", "Farhan", "Meenakshi", "Dev",
    "Shalini", "Prateek", "Anjali", "Sameer", "Rekha", "Nikhil", "Kavya", "Manoj", "Tanya", "Raghav",
    "Aparna", "Harish", "Lakshmi", "Sandeep", "Nisha", "Yash", "Payal", "Kishore", "Shruti", "Vivek",
    "Aditi", "Pankaj", "Mitali", "Sumit", "Smita", "Uday", "Ritu", "Gopal", "Vandana", "Chetan",
    "Monika", "Alok", "Geeta", "Tarun", "Seema", "Rajiv", "Sonal", "Mahesh", "Kiran", "Vinay",
]

_LAST_NAMES = [
    "Kulkarni", "Menon", "Deshmukh", "Iyer", "Malhotra", "Bose", "Joshi", "Siddiqui", "Nair", "Patel",
    "Sharma", "Verma", "Rao", "Sen", "Kapoor", "Bhattacharya", "Chauhan", "Pillai", "Agarwal", "Reddy",
]

_SLOT_SETS = [
    ["09:00 AM", "10:30 AM", "02:00 PM", "04:00 PM"],
    ["10:00 AM", "11:30 AM", "03:00 PM", "05:00 PM"],
    ["09:30 AM", "12:00 PM", "02:30 PM", "04:30 PM"],
    ["10:00 AM", "12:30 PM", "03:30 PM", "05:30 PM"],
    ["09:00 AM", "11:00 AM", "01:30 PM", "04:00 PM"],
]


def _build_100_specialists() -> list[dict]:
    records: list[dict] = []
    for i in range(100):
        specialty, descs = _SPECIALTY_META[i % len(_SPECIALTY_META)]
        first = _FIRST_NAMES[i % len(_FIRST_NAMES)]
        last = _LAST_NAMES[(i * 3 + i // len(_FIRST_NAMES)) % len(_LAST_NAMES)]
        records.append(
            {
                "name": f"Dr. {first} {last}",
                "specialty": specialty,
                "description": descs[(i // len(_SPECIALTY_META)) % len(descs)],
                "available_slots": _SLOT_SETS[i % len(_SLOT_SETS)],
                "active": True,
            }
        )
    return records


SEED_SPECIALISTS = _build_100_specialists()


def seed_specialists(db: Session) -> int:
    """Populate specialists up to 100 records if fewer than 100 exist. Returns inserted count."""
    current_count = db.execute(select(func.count(Specialist.id))).scalar() or 0
    if current_count >= len(SEED_SPECIALISTS):
        return 0

    to_insert = SEED_SPECIALISTS[current_count:]
    for item in to_insert:
        db.add(
            Specialist(
                name=item["name"],
                specialty=item["specialty"],
                description=item["description"],
                available_slots=json.dumps(item["available_slots"]),
                active=item["active"],
            )
        )
    db.commit()
    return len(to_insert)


def main() -> None:
    init_db()
    with SessionLocal() as db:
        inserted = seed_specialists(db)
        print(f"Specialist seed complete. Inserted {inserted} records.")


if __name__ == "__main__":
    main()
