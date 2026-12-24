"""Authentication, session rotation, profile, password reset, and Administrator RBAC routes."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import (
    AUTH_COOKIE_NAME,
    IS_DEV,
    REFRESH_COOKIE_NAME,
)
from app.database import get_db
from app.models.db_models import AnalysisSession, AppSetting, HumanReview, ImagePrediction, User
from app.security import (
    check_login_rate_limit,
    check_reset_rate_limit,
    clear_auth_cookies,
    clear_failed_logins,
    consume_password_reset_token,
    create_access_token,
    create_password_reset_token,
    create_refresh_session,
    decode_and_verify_token,
    extract_token_from_request,
    get_current_user,
    hash_password,
    record_failed_login,
    require_admin,
    revoke_all_user_sessions,
    revoke_refresh_token,
    revoke_token_jti,
    rotate_refresh_session,
    serialize_user,
    set_auth_cookies,
    validate_password_strength,
    verify_password,
)
from app.services.email_service import (
    clear_dev_outbox,
    list_dev_outbox_messages,
    send_password_reset_email,
)

router = APIRouter()

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,50}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)
    display_name: Optional[str] = Field(default=None, max_length=120)
    username: str = Field(..., min_length=3, max_length=80)
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)
    remember_me: bool = False


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    username: str = Field(..., min_length=3, max_length=80)
    email: str = Field(..., min_length=3, max_length=160)
    current_password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=160)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)


class SettingUpdateRequest(BaseModel):
    value: str = Field(..., max_length=500)
    description: Optional[str] = Field(default=None, max_length=255)


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(
    req: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    full_name = (req.full_name or req.display_name or "").strip()
    username = req.username.strip().lower()
    email = req.email.strip().lower()

    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Full name must be at least 2 characters.")
    if not _USERNAME_RE.match(username):
        raise HTTPException(
            status_code=400,
            detail="Username must be 3-50 characters using letters, numbers, '.', '_', or '-'.",
        )
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if req.password != req.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")

    weak_msg = validate_password_strength(req.password)
    if weak_msg:
        raise HTTPException(status_code=400, detail=weak_msg)

    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="An account with that username already exists.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with that email address already exists.")

    # Security rule: never allow self-assigned admin role during registration
    now = datetime.now(timezone.utc)
    user = User(
        id=str(uuid.uuid4()),
        full_name=full_name,
        display_name=full_name,
        username=username,
        email=email,
        password_hash=hash_password(req.password),
        role="reviewer",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    access_token, _jti, expires_at = create_access_token(user.id, user.username, user.role)
    refresh_token, _refresh_row = create_refresh_session(user, db, remember_me=False, request=request)
    csrf_token = set_auth_cookies(response, access_token, refresh_token, remember_me=False)

    return {
        "user": serialize_user(user),
        "csrf_token": csrf_token,
        "expires_at": expires_at.isoformat(),
        "message": "Account created successfully.",
    }


@router.post("/auth/login")
def login(
    req: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    identifier = req.identifier.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{client_ip}:{identifier}"
    check_login_rate_limit(rate_key)

    user = (
        db.query(User)
        .filter(or_(User.username == identifier, User.email == identifier))
        .first()
    )
    if not user or not verify_password(req.password, user.password_hash):
        record_failed_login(rate_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username/email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated by an administrator.",
        )

    clear_failed_logins(rate_key)
    access_token, _jti, expires_at = create_access_token(user.id, user.username, user.role)
    refresh_token, _refresh_row = create_refresh_session(
        user, db, remember_me=req.remember_me, request=request
    )
    csrf_token = set_auth_cookies(
        response, access_token, refresh_token, remember_me=req.remember_me
    )

    return {
        "user": serialize_user(user),
        "csrf_token": csrf_token,
        "expires_at": expires_at.isoformat(),
        "remember_me": bool(req.remember_me),
        "message": "Signed in successfully.",
    }


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    access_token = extract_token_from_request(request)
    if access_token:
        try:
            payload = decode_and_verify_token(access_token, db)
            revoke_token_jti(payload.get("jti", ""), payload.get("exp"), db)
        except HTTPException:
            pass
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh:
        revoke_refresh_token(raw_refresh, db)
    clear_auth_cookies(response)
    return {"message": "Signed out successfully."}


@router.post("/auth/refresh")
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        )

    user, new_access, new_refresh, access_exp, new_row = rotate_refresh_session(
        raw_refresh, db, request=request
    )
    # Also revoke old access token if present and valid
    old_access = request.cookies.get(AUTH_COOKIE_NAME)
    if old_access:
        try:
            payload = decode_and_verify_token(old_access, db)
            revoke_token_jti(payload.get("jti", ""), payload.get("exp"), db)
        except HTTPException:
            pass

    csrf_token = set_auth_cookies(
        response, new_access, new_refresh, remember_me=bool(new_row.remember_me)
    )
    return {
        "user": serialize_user(user),
        "csrf_token": csrf_token,
        "expires_at": access_exp.isoformat(),
        "remember_me": bool(new_row.remember_me),
    }


@router.get("/auth/me")
def get_me(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    from app.config import CSRF_COOKIE_NAME
    return {
        "user": serialize_user(current_user),
        "csrf_token": request.cookies.get(CSRF_COOKIE_NAME, ""),
    }


@router.put("/auth/profile")
def update_profile(
    req: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(req.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    full_name = req.full_name.strip()
    username = req.username.strip().lower()
    email = req.email.strip().lower()

    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Full name must be at least 2 characters.")
    if not _USERNAME_RE.match(username):
        raise HTTPException(
            status_code=400,
            detail="Username must be 3-50 characters using letters, numbers, '.', '_', or '-'.",
        )
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    if (
        username != current_user.username
        and db.query(User).filter(User.username == username, User.id != current_user.id).first()
    ):
        raise HTTPException(status_code=409, detail="That username is already taken.")

    if (
        email != (current_user.email or "").lower()
        and db.query(User).filter(User.email == email, User.id != current_user.id).first()
    ):
        raise HTTPException(status_code=409, detail="That email address is already registered.")

    # Never allow role change through profile update!
    current_user.full_name = full_name
    current_user.display_name = full_name
    current_user.username = username
    current_user.email = email
    current_user.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(current_user)

    return {
        "user": serialize_user(current_user),
        "message": "Profile updated successfully.",
    }


@router.post("/auth/change-password")
def change_password(
    req: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(req.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    if req.new_password != req.confirm_password:
        raise HTTPException(status_code=400, detail="New passwords do not match.")
    weak_msg = validate_password_strength(req.new_password)
    if weak_msg:
        raise HTTPException(status_code=400, detail=weak_msg)
    if verify_password(req.new_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="New password must be different from current password.")

    old_access = extract_token_from_request(request)
    if old_access:
        try:
            payload = decode_and_verify_token(old_access, db)
            revoke_token_jti(payload.get("jti", ""), payload.get("exp"), db)
        except HTTPException:
            pass

    # Revoke ALL other active refresh sessions for security
    revoke_all_user_sessions(current_user.id, db)

    current_user.password_hash = hash_password(req.new_password)
    current_user.updated_at = datetime.now(timezone.utc)
    db.commit()

    new_access, _jti, expires_at = create_access_token(
        current_user.id, current_user.username, current_user.role
    )
    new_refresh, _row = create_refresh_session(
        current_user, db, remember_me=False, request=request
    )
    csrf_token = set_auth_cookies(response, new_access, new_refresh, remember_me=False)

    return {
        "user": serialize_user(current_user),
        "csrf_token": csrf_token,
        "expires_at": expires_at.isoformat(),
        "message": "Password updated. All other active sessions have been signed out.",
    }


@router.post("/auth/forgot-password")
def forgot_password(
    req: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    check_reset_rate_limit(f"reset:{client_ip}")

    identifier = req.identifier.strip().lower()
    user = (
        db.query(User)
        .filter(or_(User.username == identifier, User.email == identifier))
        .first()
    )

    if user and user.is_active and user.email:
        raw_token, _expires_at = create_password_reset_token(user, db, requested_ip=client_ip)
        full_name = (user.full_name or user.display_name or user.username).strip()
        send_password_reset_email(user.email, full_name, raw_token)

    # Anti-enumeration: ALWAYS return identical generic response (NEVER expose reset token!)
    return {
        "message": (
            "If an active account matches that email or username, a password reset link "
            "has been prepared in the local development email outbox."
        ),
        "dev_outbox_available": IS_DEV,
    }


@router.post("/auth/reset-password")
def reset_password(
    req: ResetPasswordRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    if req.new_password != req.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")
    weak_msg = validate_password_strength(req.new_password)
    if weak_msg:
        raise HTTPException(status_code=400, detail=weak_msg)

    user = consume_password_reset_token(req.token, db)
    user.password_hash = hash_password(req.new_password)
    user.updated_at = datetime.now(timezone.utc)
    db.commit()

    # Revoke ALL existing authenticated sessions for this user
    revoke_all_user_sessions(user.id, db)
    clear_auth_cookies(response)
    return {"message": "Password has been reset successfully. Please sign in with your new password."}


@router.get("/auth/dev-outbox")
def get_dev_outbox():
    """Protected development-only local email outbox for hackathon password-reset testing.

    Strictly disabled (404) when APP_ENV != 'development'.
    """
    if not IS_DEV:
        raise HTTPException(status_code=404, detail="Not found.")
    return {
        "mode": "development_only",
        "messages": list_dev_outbox_messages(limit=15),
    }


@router.delete("/auth/dev-outbox")
def purge_dev_outbox():
    if not IS_DEV:
        raise HTTPException(status_code=404, detail="Not found.")
    clear_dev_outbox()
    return {"cleared": True}


# --- Administrator RBAC Routes ---


@router.get("/admin/users")
def admin_list_users(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.created_at.desc()).all()
    items = []
    for u in users:
        count = db.query(func.count(AnalysisSession.id)).filter(AnalysisSession.user_id == u.id).scalar() or 0
        row = serialize_user(u)
        row["analysis_count"] = int(count)
        items.append(row)
    return {"users": items}


@router.post("/admin/users/{user_id}/toggle-active")
def admin_toggle_user(
    user_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Administrators cannot deactivate their own account.")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    user.is_active = not bool(user.is_active)
    if not user.is_active:
        revoke_all_user_sessions(user.id, db)
    db.commit()
    db.refresh(user)
    return {"user": serialize_user(user)}


@router.get("/admin/stats")
def admin_stats(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    total_users = db.query(func.count(User.id)).scalar() or 0
    total_sessions = db.query(func.count(AnalysisSession.id)).scalar() or 0
    total_images = db.query(func.count(ImagePrediction.id)).scalar() or 0
    total_abnormal = db.query(func.count(ImagePrediction.id)).filter(
        ImagePrediction.prediction_status == "Potentially Abnormal"
    ).scalar() or 0
    total_uncertain = db.query(func.count(ImagePrediction.id)).filter(
        ImagePrediction.prediction_status == "Uncertain"
    ).scalar() or 0
    total_reviews = db.query(func.count(HumanReview.id)).scalar() or 0
    return {
        "total_users": int(total_users),
        "total_sessions": int(total_sessions),
        "total_images": int(total_images),
        "total_potentially_abnormal": int(total_abnormal),
        "total_uncertain": int(total_uncertain),
        "requires_human_review": int(total_abnormal + total_uncertain),
        "total_simulated_reviews": int(total_reviews),
    }


@router.get("/admin/settings")
def admin_get_settings(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.query(AppSetting).order_by(AppSetting.key.asc()).all()
    return {
        "settings": [
            {
                "key": r.key,
                "value": r.value,
                "description": r.description,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in rows
        ]
    }


@router.put("/admin/settings/{key}")
def admin_update_setting(
    key: str,
    req: SettingUpdateRequest,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not re.match(r"^[a-z0-9_]{2,80}$", key):
        raise HTTPException(status_code=400, detail="Invalid setting key.")
    row = db.query(AppSetting).filter(AppSetting.key == key).first()
    if row:
        row.value = req.value.strip()
        if req.description is not None:
            row.description = req.description.strip()
    else:
        row = AppSetting(key=key, value=req.value.strip(), description=(req.description or "").strip())
        db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "setting": {
            "key": row.key,
            "value": row.value,
            "description": row.description,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
    }
