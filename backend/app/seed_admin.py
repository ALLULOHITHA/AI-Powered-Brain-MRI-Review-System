"""CLI helper to create or promote a local Administrator demo account without hardcoding secrets."""

from __future__ import annotations

import argparse
import getpass
import sys
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal, init_db
from app.models.db_models import User
from app.security import hash_password, validate_password_strength


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or promote an Administrator demo account")
    parser.add_argument("--username", required=True)
    parser.add_argument("--display-name", default="Demo Administrator")
    parser.add_argument("--email", default="admin.demo@example.invalid")
    parser.add_argument("--password", default="", help="Optional; if omitted, prompted securely")
    args = parser.parse_args()

    init_db()
    username = args.username.strip().lower()
    password = args.password or getpass.getpass("Enter administrator password: ")
    weak = validate_password_strength(password)
    if weak:
        raise SystemExit(f"Weak password: {weak}")

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if user:
            user.role = "admin"
            user.is_active = True
            user.full_name = args.display_name.strip()
            user.display_name = args.display_name.strip()
            user.password_hash = hash_password(password)
            print(f"Updated existing user '{username}' to role='admin'.")
        else:
            user = User(
                id=str(uuid.uuid4()),
                full_name=args.display_name.strip(),
                display_name=args.display_name.strip(),
                username=username,
                email=args.email.strip().lower() or None,
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
            db.add(user)
            print(f"Created Administrator demo account '{username}'.")
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    main()
