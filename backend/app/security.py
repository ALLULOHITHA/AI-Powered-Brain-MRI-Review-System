"""Authentication, bcrypt hashing, JWT access & refresh token rotation, CSRF, rate limiting, and reset tokens."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    AUTH_COOKIE_NAME,
    COOKIE_SAMESITE,
    COOKIE_SECURE,
    CSRF_COOKIE_NAME,
    JWT_ALGORITHM,
    JWT_SECRET_KEY,
    LOGIN_RATE_LIMIT_MAX,
    LOGIN_RATE_LIMIT_WINDOW_SECONDS,
    PASSWORD_RESET_EXPIRE_MINUTES,
    REFRESH_COOKIE_NAME,
    REFRESH_TOKEN_EXPIRE_DAYS,
    RESET_RATE_LIMIT_MAX,
    RESET_RATE_LIMIT_WINDOW_SECONDS,
)
from app.database import get_db
from app.models.db_models import PasswordResetToken, RefreshSession, RevokedToken, User

# --- Hashing helpers ---


def hash_token_sha256(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except Exception:
        return False


def validate_password_strength(password: str) -> Optional[str]:
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not any(c.isupper() for c in password):
        return "Password must include at least one uppercase letter."
    if not any(c.islower() for c in password):
        return "Password must include at least one lowercase letter."
    if not any(c.isdigit() for c in password):
        return "Password must include at least one number."
    return None


def _ensure_aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# --- Sliding-window Rate Limiters ---

_RATE_LOCK = threading.Lock()
_LOGIN_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)
_RESET_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)


def _prune(bucket: deque[float], now: float, window: int) -> None:
    cutoff = now - window
    while bucket and bucket[0] < cutoff:
        bucket.popleft()


def check_login_rate_limit(key: str) -> None:
    now = time.monotonic()
    with _RATE_LOCK:
        bucket = _LOGIN_ATTEMPTS[key]
        _prune(bucket, now, LOGIN_RATE_LIMIT_WINDOW_SECONDS)
        if len(bucket) >= LOGIN_RATE_LIMIT_MAX:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Too many failed login attempts. Please wait "
                    f"{LOGIN_RATE_LIMIT_WINDOW_SECONDS // 60} minutes before trying again."
                ),
            )


def record_failed_login(key: str) -> None:
    now = time.monotonic()
    with _RATE_LOCK:
        bucket = _LOGIN_ATTEMPTS[key]
        _prune(bucket, now, LOGIN_RATE_LIMIT_WINDOW_SECONDS)
        bucket.append(now)


def clear_failed_logins(key: str) -> None:
    with _RATE_LOCK:
        _LOGIN_ATTEMPTS.pop(key, None)


def check_reset_rate_limit(key: str) -> None:
    now = time.monotonic()
    with _RATE_LOCK:
        bucket = _RESET_ATTEMPTS[key]
        _prune(bucket, now, RESET_RATE_LIMIT_WINDOW_SECONDS)
        if len(bucket) >= RESET_RATE_LIMIT_MAX:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Too many password reset requests. Please wait "
                    f"{RESET_RATE_LIMIT_WINDOW_SECONDS // 60} minutes before trying again."
                ),
            )
        bucket.append(now)


# --- JWT Creation & Cookie Management ---


def create_access_token(user_id: str, username: str, role: str) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    jti = str(uuid.uuid4())
    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "type": "access",
    }
    token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, jti, expires_at


def create_refresh_session(
    user: User,
    db: Session,
    remember_me: bool = False,
    request: Optional[Request] = None,
) -> tuple[str, RefreshSession]:
    """Create a DB-backed opaque refresh token (stored hashed via SHA-256)."""
    raw_token = secrets.token_urlsafe(48)
    jti = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    ttl_days = REFRESH_TOKEN_EXPIRE_DAYS if remember_me else 1
    expires_at = now + timedelta(days=ttl_days)

    ua = (request.headers.get("user-agent", "")[:250] if request else None)
    ip = (request.client.host if (request and request.client) else None)

    row = RefreshSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        jti=jti,
        token_hash=hash_token_sha256(raw_token),
        remember_me=bool(remember_me),
        user_agent=ua,
        ip_address=ip,
        expires_at=expires_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return raw_token, row


def rotate_refresh_session(
    raw_refresh_token: str,
    db: Session,
    request: Optional[Request] = None,
) -> tuple[User, str, str, datetime, RefreshSession]:
    """Atomically rotate a refresh token; detects reuse of revoked tokens."""
    token_hash = hash_token_sha256(raw_refresh_token)
    session = db.query(RefreshSession).filter(RefreshSession.token_hash == token_hash).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid. Please sign in again.",
        )

    now = datetime.now(timezone.utc)
    if session.revoked_at is not None:
        # Refresh token reuse detected — revoke all sessions for this user for safety!
        revoke_all_user_sessions(session.user_id, db)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session security violation detected. Please sign in again.",
        )

    if _ensure_aware_utc(session.expires_at) <= now:
        session.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        )

    user = db.query(User).filter(User.id == session.user_id).first()
    if not user or not user.is_active:
        session.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found or deactivated.",
        )

    # Issue new refresh token & revoke the previous one
    new_raw = secrets.token_urlsafe(48)
    new_jti = str(uuid.uuid4())
    ttl_days = REFRESH_TOKEN_EXPIRE_DAYS if session.remember_me else 1
    new_expires = now + timedelta(days=ttl_days)

    ua = (request.headers.get("user-agent", "")[:250] if request else session.user_agent)
    ip = (request.client.host if (request and request.client) else session.ip_address)

    new_row = RefreshSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        jti=new_jti,
        token_hash=hash_token_sha256(new_raw),
        remember_me=bool(session.remember_me),
        user_agent=ua,
        ip_address=ip,
        expires_at=new_expires,
    )
    session.revoked_at = now
    session.replaced_by_jti = new_jti
    db.add(new_row)
    db.commit()
    db.refresh(new_row)

    access_token, _access_jti, access_exp = create_access_token(user.id, user.username, user.role)
    return user, access_token, new_raw, access_exp, new_row


def revoke_refresh_token(raw_refresh_token: Optional[str], db: Session) -> None:
    if not raw_refresh_token:
        return
    token_hash = hash_token_sha256(raw_refresh_token)
    session = db.query(RefreshSession).filter(RefreshSession.token_hash == token_hash).first()
    if session and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()


def revoke_all_user_sessions(user_id: str, db: Session, except_jti: Optional[str] = None) -> None:
    now = datetime.now(timezone.utc)
    q = db.query(RefreshSession).filter(
        RefreshSession.user_id == user_id,
        RefreshSession.revoked_at.is_(None),
    )
    if except_jti:
        q = q.filter(RefreshSession.jti != except_jti)
    for row in q.all():
        row.revoked_at = now
    db.commit()


def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: Optional[str] = None,
    remember_me: bool = False,
) -> str:
    csrf_token = secrets.token_urlsafe(32)
    samesite = COOKIE_SAMESITE if COOKIE_SAMESITE in ("lax", "strict", "none") else "lax"
    access_max_age = ACCESS_TOKEN_EXPIRE_MINUTES * 60
    refresh_max_age = REFRESH_TOKEN_EXPIRE_DAYS * 86400 if remember_me else None

    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=samesite,
        max_age=access_max_age,
        path="/",
    )
    if refresh_token:
        response.set_cookie(
            key=REFRESH_COOKIE_NAME,
            value=refresh_token,
            httponly=True,
            secure=COOKIE_SECURE,
            samesite=samesite,
            max_age=refresh_max_age,  # None => session cookie unless Remember Me is checked
            path="/",
        )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=COOKIE_SECURE,
        samesite=samesite,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 86400 if remember_me else None,
        path="/",
    )
    return csrf_token


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


def extract_token_from_request(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(AUTH_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip() or None
    return None


def decode_and_verify_token(token: str, db: Session) -> dict:
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )

    if payload.get("type") != "access" or not payload.get("sub") or not payload.get("jti"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
        )

    revoked = db.query(RevokedToken).filter(RevokedToken.jti == payload["jti"]).first()
    if revoked is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been logged out. Please sign in again.",
        )
    return payload


def revoke_token_jti(jti: str, exp_timestamp: Optional[int], db: Session) -> None:
    if not jti:
        return
    exists = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
    if exists:
        return
    if exp_timestamp:
        expires_at = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
    else:
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    db.add(RevokedToken(jti=jti, expires_at=expires_at))
    now = datetime.now(timezone.utc)
    db.query(RevokedToken).filter(RevokedToken.expires_at < now).delete(synchronize_session=False)
    db.commit()


def verify_csrf_if_cookie_auth(request: Request) -> None:
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if AUTH_COOKIE_NAME not in request.cookies and REFRESH_COOKIE_NAME not in request.cookies:
        return
    if request.url.path in (
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/forgot-password",
        "/api/auth/reset-password",
    ):
        return
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
    csrf_header = request.headers.get("X-CSRF-Token", "")
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed. Please refresh the page and try again.",
        )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    verify_csrf_if_cookie_auth(request)
    token = extract_token_from_request(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    payload = decode_and_verify_token(token, db)
    user = db.query(User).filter(User.id == payload["sub"]).first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found or deactivated.",
        )
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges are required for this action.",
        )
    return current_user


# --- Password Reset Tokens ---


def create_password_reset_token(
    user: User,
    db: Session,
    requested_ip: Optional[str] = None,
) -> tuple[str, datetime]:
    """Invalidate prior unused reset tokens for this user and create a new single-use hashed token."""
    now = datetime.now(timezone.utc)
    # Mark any prior unused tokens as used to prevent clutter/reuse
    prior = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .all()
    )
    for row in prior:
        row.used_at = now

    raw_token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(minutes=PASSWORD_RESET_EXPIRE_MINUTES)
    db.add(
        PasswordResetToken(
            id=str(uuid.uuid4()),
            user_id=user.id,
            token_hash=hash_token_sha256(raw_token),
            expires_at=expires_at,
            requested_ip=requested_ip,
        )
    )
    db.commit()
    return raw_token, expires_at


def consume_password_reset_token(raw_token: str, db: Session) -> User:
    token_hash = hash_token_sha256(raw_token.strip())
    row = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == token_hash).first()
    if not row:
        raise HTTPException(status_code=400, detail="Invalid or unrecognized password reset link.")
    if row.used_at is not None:
        raise HTTPException(status_code=400, detail="This password reset link has already been used.")
    if _ensure_aware_utc(row.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="This password reset link has expired. Request a new one.")

    user = db.query(User).filter(User.id == row.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail="Unable to reset password for this account.")

    row.used_at = datetime.now(timezone.utc)
    db.commit()
    return user


# --- User Serialization (Dynamic — no hardcoded demo placeholders!) ---


def compute_initials(full_name: str, username: str = "") -> str:
    parts = [p for p in (full_name or "").strip().split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (username[:2] or "U").upper()


def serialize_user(user: User) -> dict:
    full_name = (user.full_name or user.display_name or user.username).strip()
    role_label = "Administrator" if user.role == "admin" else "Reviewer"
    return {
        "id": user.id,
        "full_name": full_name,
        "display_name": full_name,  # alias for compatibility
        "username": user.username,
        "email": user.email,
        "initials": compute_initials(full_name, user.username),
        "role": user.role,
        "role_label": role_label,
        "is_active": bool(user.is_active),
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "updated_at": (user.updated_at or user.created_at).isoformat() if (user.updated_at or user.created_at) else None,
    }
