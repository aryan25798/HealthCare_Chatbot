"""CLI helper to create an initial ADMIN or STAFF user safely."""

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal, init_db  # noqa: E402
from app.services.staff_auth_service import StaffAuthService  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a CareRoute Staff or Admin user.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--full-name", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--role", choices=["STAFF", "RECEPTIONIST", "DOCTOR", "ADMIN"], default="ADMIN")
    parser.add_argument("--must-change-password", action="store_true")
    args = parser.parse_args()

    init_db()
    with SessionLocal() as db:
        user = StaffAuthService(db).create_user(
            username=args.username,
            full_name=args.full_name,
            password=args.password,
            role=args.role,
            must_change_password=args.must_change_password,
        )
        print(f"Created {user.role} user '{user.username}' (id={user.id}).")


if __name__ == "__main__":
    main()
