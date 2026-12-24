"""SQLAlchemy ORM models for users, sessions/refresh tokens, reset tokens, analyses, predictions, summaries, reviews, and evaluations."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, index=True)
    # Kept synchronized with full_name for backward compatibility with existing DB rows
    display_name = Column(String(120), nullable=False)
    full_name = Column(String(120), nullable=True)
    username = Column(String(80), unique=True, nullable=False, index=True)
    email = Column(String(160), unique=True, nullable=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(32), nullable=False, default="reviewer", index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=True, default=utcnow, onupdate=utcnow)

    analyses = relationship(
        "AnalysisSession",
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    reviews = relationship("HumanReview", back_populates="reviewer")
    refresh_sessions = relationship(
        "RefreshSession",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    reset_tokens = relationship(
        "PasswordResetToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti = Column(String(64), primary_key=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class RefreshSession(Base):
    """Server-side tracked refresh tokens supporting rotation, Remember Me, and revocation."""

    __tablename__ = "refresh_sessions"

    id = Column(String(36), primary_key=True, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    jti = Column(String(64), unique=True, nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    remember_me = Column(Boolean, nullable=False, default=False)
    user_agent = Column(String(255), nullable=True)
    ip_address = Column(String(64), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    replaced_by_jti = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="refresh_sessions")


class PasswordResetToken(Base):
    """Single-use, hashed, expiring password reset tokens."""

    __tablename__ = "password_reset_tokens"

    id = Column(String(36), primary_key=True, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    used_at = Column(DateTime(timezone=True), nullable=True)
    requested_ip = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="reset_tokens")


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String(80), primary_key=True)
    value = Column(Text, nullable=False)
    description = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class AnalysisSession(Base):
    __tablename__ = "analysis_sessions"

    id = Column(String(36), primary_key=True, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_name = Column(String(160), nullable=False)
    collection_type = Column(String(40), nullable=False, default="MRI Image Batch")
    source_format = Column(String(40), nullable=False, default="multi-image")
    is_verified_series = Column(Boolean, nullable=False, default=False)
    total_images = Column(Integer, nullable=False, default=0)
    analyzed_count = Column(Integer, nullable=False, default=0)
    abnormal_count = Column(Integer, nullable=False, default=0)
    uncertain_count = Column(Integer, nullable=False, default=0)
    not_flagged_count = Column(Integer, nullable=False, default=0)
    failed_count = Column(Integer, nullable=False, default=0)
    duplicates_skipped = Column(Integer, nullable=False, default=0)
    status = Column(String(32), nullable=False, default="uploaded", index=True)
    review_status = Column(String(48), nullable=False, default="Pending Review", index=True)
    model_architecture = Column(String(120), nullable=True)
    model_classes_json = Column(Text, nullable=True)
    capability_note = Column(Text, nullable=True)
    warnings_json = Column(Text, nullable=True)
    processing_duration_seconds = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    analyzed_at = Column(DateTime(timezone=True), nullable=True)

    owner = relationship("User", back_populates="analyses")
    images = relationship(
        "ImagePrediction",
        back_populates="analysis",
        cascade="all, delete-orphan",
        order_by="ImagePrediction.image_number",
    )
    summaries = relationship(
        "AISummary",
        back_populates="analysis",
        cascade="all, delete-orphan",
        order_by="AISummary.created_at.desc()",
    )
    reviews = relationship(
        "HumanReview",
        back_populates="analysis",
        cascade="all, delete-orphan",
        order_by="HumanReview.updated_at.desc()",
    )


class ImagePrediction(Base):
    __tablename__ = "image_predictions"

    id = Column(String(36), primary_key=True, index=True)
    analysis_id = Column(String(36), ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(String(36), nullable=False, index=True)
    image_number = Column(Integer, nullable=False)
    original_filename = Column(String(255), nullable=False)
    storage_relpath = Column(String(512), nullable=False)
    gradcam_relpath = Column(String(512), nullable=True)
    slice_axis = Column(String(64), nullable=True)
    ordering_note = Column(String(64), nullable=False, default="Display order (natural filename)")
    sha256 = Column(String(64), nullable=True)
    predicted_class = Column(String(80), nullable=True)
    confidence_score = Column(Float, nullable=True)
    probabilities_json = Column(Text, nullable=True)
    prediction_status = Column(String(32), nullable=False, default="Pending", index=True)
    requires_human_review = Column(Boolean, nullable=False, default=False)
    processing_status = Column(String(32), nullable=False, default="uploaded")
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    analysis = relationship("AnalysisSession", back_populates="images")

    __table_args__ = (
        Index("ix_image_predictions_analysis_num", "analysis_id", "image_number"),
    )


class AISummary(Base):
    __tablename__ = "ai_summaries"

    id = Column(String(36), primary_key=True, index=True)
    analysis_id = Column(String(36), ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    generated_summary = Column(Text, nullable=False)
    llm_model_name = Column(String(120), nullable=False)
    summary_source = Column(String(32), nullable=False)
    disclaimer = Column(Text, nullable=False)
    deterministic_checks_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    analysis = relationship("AnalysisSession", back_populates="summaries")
    evaluations = relationship(
        "SummaryEvaluation",
        back_populates="summary",
        cascade="all, delete-orphan",
        order_by="SummaryEvaluation.created_at.desc()",
    )


class HumanReview(Base):
    __tablename__ = "human_reviews"

    id = Column(String(36), primary_key=True, index=True)
    analysis_id = Column(String(36), ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(String(36), nullable=True, index=True)
    reviewer_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    reviewer_username = Column(String(80), nullable=True)
    decision = Column(String(64), nullable=False)
    notes = Column(Text, nullable=False, default="")
    is_simulated = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    analysis = relationship("AnalysisSession", back_populates="reviews")
    reviewer = relationship("User", back_populates="reviews")


class SummaryEvaluation(Base):
    __tablename__ = "summary_evaluations"

    id = Column(String(36), primary_key=True, index=True)
    summary_id = Column(String(36), ForeignKey("ai_summaries.id", ondelete="CASCADE"), nullable=False, index=True)
    evaluator_model = Column(String(120), nullable=True)
    evaluated = Column(Boolean, nullable=False, default=False)
    accuracy_score = Column(Integer, nullable=True)
    completeness_score = Column(Integer, nullable=True)
    no_invented_findings_score = Column(Integer, nullable=True)
    clarity_score = Column(Integer, nullable=True)
    cautious_wording_score = Column(Integer, nullable=True)
    average_score = Column(Float, nullable=True)
    judge_feedback = Column(Text, nullable=True)
    deterministic_pass = Column(Boolean, nullable=True)
    deterministic_details_json = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    summary = relationship("AISummary", back_populates="evaluations")
