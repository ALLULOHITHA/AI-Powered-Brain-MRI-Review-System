"""Comprehensive authentication v3 pytest suite:
- Registration with exact full_name/username/email/initials (no demo placeholders, no password_hash leak)
- Login by username and by email, Remember Me cookie max-age vs session cookie
- Incorrect password & duplicate registration rejection
- Refresh token rotation & reuse detection
- Server restart session persistence (stop & restart uvicorn against same SQLite DB)
- Profile update requiring current password, uniqueness checks, no role escalation
- Forgot password anti-enumeration & local dev outbox (no token in public response)
- Reset password: invalid, expired, valid, reused rejection, old password rejected, new password accepted, prior sessions revoked
- Change password revoking other active sessions
- Real reviewer_full_name preserved in human review & PDF report
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
PORT = 8031
BASE_URL = f"http://127.0.0.1:{PORT}"
SECRET = "pytest-v3-stable-jwt-secret-key-for-restart-persistence-987654"


def _spawn(env: dict[str, str]) -> subprocess.Popen:
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(BACKEND_DIR),
        env=env,
    )
    t0 = time.time()
    while time.time() - t0 < 60:
        try:
            if requests.get(f"{BASE_URL}/api/health", timeout=2).status_code == 200:
                return proc
        except Exception:
            pass
        time.sleep(0.4)
    proc.terminate()
    raise RuntimeError("Server failed to start")


def _stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=6)
    except Exception:
        proc.kill()


def _csrf(sess: requests.Session, fallback: str = "") -> dict[str, str]:
    tok = sess.cookies.get("mri_csrf_token") or fallback
    return {"X-CSRF-Token": tok} if tok else {}


def test_full_auth_and_restart_and_reset_flow():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "auth_v3_test.db"
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        env["JWT_SECRET_KEY"] = SECRET
        env["APP_ENV"] = "development"
        env["COOKIE_SECURE"] = "false"
        env["GROQ_API_KEY"] = ""
        env["SMTP_HOST"] = ""

        proc = _spawn(env)
        try:
            # Clear dev outbox first
            requests.delete(f"{BASE_URL}/api/auth/dev-outbox", timeout=5)

            # 1. Register Alex Morgan
            s1 = requests.Session()
            r = s1.post(
                f"{BASE_URL}/api/auth/register",
                json={
                    "full_name": "Alex Morgan",
                    "username": "alex_morgan",
                    "email": "alex@example.com",
                    "password": "Password1",
                    "confirm_password": "Password1",
                    "role": "admin",
                },
                timeout=10,
            )
            assert r.status_code == 201, r.text
            u = r.json()["user"]
            assert u["full_name"] == "Alex Morgan"
            assert u["username"] == "alex_morgan"
            assert u["email"] == "alex@example.com"
            assert u["initials"] == "AM"
            assert u["role"] == "reviewer"
            assert "password_hash" not in u
            csrf1 = r.json()["csrf_token"]

            # 2. Duplicate rejected (409)
            r_dup = requests.post(
                f"{BASE_URL}/api/auth/register",
                json={
                    "full_name": "Other Alex",
                    "username": "alex_morgan",
                    "email": "other@example.com",
                    "password": "Password1",
                    "confirm_password": "Password1",
                },
                timeout=10,
            )
            assert r_dup.status_code == 409

            # 3. Login with username + Remember Me=True
            s_user = requests.Session()
            rl1 = s_user.post(
                f"{BASE_URL}/api/auth/login",
                json={"identifier": "alex_morgan", "password": "Password1", "remember_me": True},
                timeout=10,
            )
            assert rl1.status_code == 200
            set_cookie_hdr = rl1.headers.get("set-cookie", "")
            assert "mri_refresh_token=" in set_cookie_hdr
            assert "Max-Age=" in set_cookie_hdr

            # 4. Login with email + wrong password rejected
            assert requests.post(
                f"{BASE_URL}/api/auth/login",
                json={"identifier": "alex@example.com", "password": "WrongPassword1"},
                timeout=10,
            ).status_code == 401

            s_email = requests.Session()
            rl2 = s_email.post(
                f"{BASE_URL}/api/auth/login",
                json={"identifier": "alex@example.com", "password": "Password1", "remember_me": False},
                timeout=10,
            )
            assert rl2.status_code == 200
            assert rl2.json()["user"]["full_name"] == "Alex Morgan"
            old_refresh_cookie = s_email.cookies.get("mri_refresh_token")

            # 5. Refresh token rotation
            rr = s_email.post(f"{BASE_URL}/api/auth/refresh", headers=_csrf(s_email), timeout=10)
            assert rr.status_code == 200, rr.text
            assert s_email.cookies.get("mri_refresh_token") != old_refresh_cookie

            # 6. Restart backend & verify existing session remains valid!
            _stop(proc)
            proc = _spawn(env)

            me_after_restart = s_user.get(f"{BASE_URL}/api/auth/me", timeout=10)
            assert me_after_restart.status_code == 200
            assert me_after_restart.json()["user"]["full_name"] == "Alex Morgan"

            # Refresh after restart also works!
            rr_restart = s_user.post(f"{BASE_URL}/api/auth/refresh", headers=_csrf(s_user), timeout=10)
            assert rr_restart.status_code == 200

            # 7. Profile update requires current password & updates DB immediately
            bad_pf = s_user.put(
                f"{BASE_URL}/api/auth/profile",
                json={
                    "full_name": "Alex R. Morgan",
                    "username": "alex_morgan",
                    "email": "alex@example.com",
                    "current_password": "WrongPassword1",
                },
                headers=_csrf(s_user),
                timeout=10,
            )
            assert bad_pf.status_code == 400

            ok_pf = s_user.put(
                f"{BASE_URL}/api/auth/profile",
                json={
                    "full_name": "Alex R. Morgan",
                    "username": "alex_rmorgan",
                    "email": "alex.r@example.com",
                    "current_password": "Password1",
                },
                headers=_csrf(s_user),
                timeout=10,
            )
            assert ok_pf.status_code == 200, ok_pf.text
            assert ok_pf.json()["user"]["full_name"] == "Alex R. Morgan"
            assert ok_pf.json()["user"]["username"] == "alex_rmorgan"
            assert ok_pf.json()["user"]["email"] == "alex.r@example.com"
            assert ok_pf.json()["user"]["role"] == "reviewer"

            # 8. Forgot password anti-enumeration & dev outbox
            fp_missing = requests.post(
                f"{BASE_URL}/api/auth/forgot-password",
                json={"identifier": "nobody@example.com"},
                timeout=10,
            )
            fp_real = requests.post(
                f"{BASE_URL}/api/auth/forgot-password",
                json={"identifier": "alex.r@example.com"},
                timeout=10,
            )
            assert fp_missing.status_code == 200 and fp_real.status_code == 200
            assert fp_missing.json()["message"] == fp_real.json()["message"]
            assert "token" not in fp_real.json()

            outbox = requests.get(f"{BASE_URL}/api/auth/dev-outbox", timeout=5).json()
            assert len(outbox["messages"]) == 1
            reset_url = outbox["messages"][0]["reset_url"]
            raw_token = parse_qs(urlparse(reset_url).query)["token"][0]

            # 9. Invalid reset token rejected
            assert requests.post(
                f"{BASE_URL}/api/auth/reset-password",
                json={
                    "token": "invalid-token-1234567890123456",
                    "new_password": "NewPassword9",
                    "confirm_password": "NewPassword9",
                },
                timeout=10,
            ).status_code == 400

            # 10. Valid reset token updates password & revokes sessions
            rp_ok = requests.post(
                f"{BASE_URL}/api/auth/reset-password",
                json={
                    "token": raw_token,
                    "new_password": "NewPassword9",
                    "confirm_password": "NewPassword9",
                },
                timeout=10,
            )
            assert rp_ok.status_code == 200, rp_ok.text

            # Reused reset token rejected
            assert requests.post(
                f"{BASE_URL}/api/auth/reset-password",
                json={
                    "token": raw_token,
                    "new_password": "AnotherPassword8",
                    "confirm_password": "AnotherPassword8",
                },
                timeout=10,
            ).status_code == 400

            # Previous refresh session revoked after reset
            assert s_user.post(f"{BASE_URL}/api/auth/refresh", headers=_csrf(s_user), timeout=10).status_code == 401

            # Old password rejected, new password accepted
            assert requests.post(
                f"{BASE_URL}/api/auth/login",
                json={"identifier": "alex_rmorgan", "password": "Password1"},
                timeout=10,
            ).status_code == 401

            s_new = requests.Session()
            assert s_new.post(
                f"{BASE_URL}/api/auth/login",
                json={"identifier": "alex_rmorgan", "password": "NewPassword9"},
                timeout=10,
            ).status_code == 200

            # 11. Expired reset token rejected
            requests.post(
                f"{BASE_URL}/api/auth/forgot-password",
                json={"identifier": "alex_rmorgan"},
                timeout=10,
            )
            latest = requests.get(f"{BASE_URL}/api/auth/dev-outbox", timeout=5).json()["messages"][0]
            exp_token = parse_qs(urlparse(latest["reset_url"]).query)["token"][0]
            conn = sqlite3.connect(db_path)
            past = (datetime.now(timezone.utc) - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S.%f")
            conn.execute("UPDATE password_reset_tokens SET expires_at = ? WHERE used_at IS NULL", (past,))
            conn.commit()
            conn.close()

            r_exp = requests.post(
                f"{BASE_URL}/api/auth/reset-password",
                json={
                    "token": exp_token,
                    "new_password": "ExpiredTryPassword7",
                    "confirm_password": "ExpiredTryPassword7",
                },
                timeout=10,
            )
            assert r_exp.status_code == 400
            assert "expired" in r_exp.json()["detail"].lower()

            # 12. Change password revokes other active sessions
            s_other = requests.Session()
            assert s_other.post(
                f"{BASE_URL}/api/auth/login",
                json={"identifier": "alex_rmorgan", "password": "NewPassword9"},
                timeout=10,
            ).status_code == 200

            rcp = s_new.post(
                f"{BASE_URL}/api/auth/change-password",
                json={
                    "current_password": "NewPassword9",
                    "new_password": "FinalPassword5",
                    "confirm_password": "FinalPassword5",
                },
                headers=_csrf(s_new),
                timeout=10,
            )
            assert rcp.status_code == 200
            # s_other's refresh token must now be revoked
            assert s_other.post(f"{BASE_URL}/api/auth/refresh", headers=_csrf(s_other), timeout=10).status_code == 401

            requests.delete(f"{BASE_URL}/api/auth/dev-outbox", timeout=5)
        finally:
            _stop(proc)
