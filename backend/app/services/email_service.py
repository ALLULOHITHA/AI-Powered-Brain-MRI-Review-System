"""Development-only local email delivery service (Mailpit SMTP or protected file outbox).

Security guarantee:
- NEVER sends real external emails in development/hackathon mode.
- NEVER returns raw reset tokens inside public forgot-password API responses.
- Protected dev outbox endpoint is strictly disabled when APP_ENV != 'development'.
"""

from __future__ import annotations

import json
import smtplib
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from app.config import (
    DEV_EMAIL_OUTBOX_DIR,
    FRONTEND_URL,
    IS_DEV,
    PASSWORD_RESET_EXPIRE_MINUTES,
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PORT,
)


def send_password_reset_email(to_email: str, full_name: str, raw_reset_token: str) -> dict[str, Any]:
    """Deliver a simulated password reset email to local Mailpit (if configured) or dev file outbox."""
    reset_url = f"{FRONTEND_URL}/reset-password?token={raw_reset_token}"
    subject = "Brain MRI Review Assistant — Password Reset Request"
    created_at = datetime.now(timezone.utc).isoformat()

    plain_body = (
        f"Hello {full_name},\n\n"
        f"A password reset was requested for your Brain MRI Review Assistant account.\n"
        f"Use the link below within {PASSWORD_RESET_EXPIRE_MINUTES} minutes (single-use):\n\n"
        f"{reset_url}\n\n"
        f"If you did not request this reset, you can safely ignore this simulated message.\n"
        f"(Local development email — no external email was sent.)"
    )

    if not IS_DEV:
        # External email delivery is intentionally disabled for this hackathon project.
        # Documented in README.md how to plug in a transactional email provider in production.
        return {"delivered": False, "mode": "disabled_in_production"}

    if SMTP_HOST:
        # Local Mailpit / SMTP test server ONLY
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = SMTP_FROM
            msg["To"] = to_email
            msg.set_content(plain_body)
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=5) as smtp:
                smtp.send_message(msg)
            return {"delivered": True, "mode": "smtp_mailpit"}
        except Exception:
            pass  # Fall back to protected local file outbox

    DEV_EMAIL_OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    msg_id = str(uuid.uuid4())
    record = {
        "id": msg_id,
        "to": to_email,
        "full_name": full_name,
        "subject": subject,
        "reset_url": reset_url,
        "body": plain_body,
        "created_at": created_at,
        "expires_minutes": PASSWORD_RESET_EXPIRE_MINUTES,
        "mode": "local_dev_outbox",
    }
    out_path = DEV_EMAIL_OUTBOX_DIR / f"{int(datetime.now(timezone.utc).timestamp() * 1000)}_{msg_id[:8]}.json"
    out_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return {"delivered": True, "mode": "local_dev_outbox", "id": msg_id}


def list_dev_outbox_messages(limit: int = 20) -> list[dict[str, Any]]:
    if not IS_DEV or not DEV_EMAIL_OUTBOX_DIR.exists():
        return []
    files = sorted(DEV_EMAIL_OUTBOX_DIR.glob("*.json"), reverse=True)[:limit]
    messages: list[dict[str, Any]] = []
    for f in files:
        try:
            messages.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return messages


def clear_dev_outbox() -> None:
    if not IS_DEV or not DEV_EMAIL_OUTBOX_DIR.exists():
        return
    for f in DEV_EMAIL_OUTBOX_DIR.glob("*.json"):
        f.unlink(missing_ok=True)
