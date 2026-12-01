"""Database ORM models for D.E.V.I. healthcare portal and voice assistant."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

REFERRAL_STATUSES = (
    "Referred",
    "Awaiting diagnostic report",
    "Report available",
    "Appointment scheduled",
    "Patient arrived",
    "Follow-up required",
)

USER_ROLES = ("diagnostic", "doctor")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """Portal staff account (diagnostic lab staff or hospital doctor)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    facility_name: Mapped[str] = mapped_column(String(180), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Patient(Base):
    """Shared patient referral record used by portal roles and the voice assistant."""

    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patient_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    patient_name: Mapped[str] = mapped_column(String(140), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    birth_year: Mapped[int] = mapped_column(Integer, nullable=False)
    verification_pin_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)

    referring_hospital: Mapped[str] = mapped_column(String(200), nullable=False)
    receiving_hospital: Mapped[str] = mapped_column(String(200), nullable=False)
    receiving_hospital_contact: Mapped[str] = mapped_column(String(180), nullable=False, default="")
    diagnostic_centre: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    referral_date: Mapped[date] = mapped_column(Date, nullable=False)
    appointment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    referral_status: Mapped[str] = mapped_column(String(64), default="Referred", nullable=False, index=True)

    patient_arrived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    follow_up_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    follow_up_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    clinical_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_synthetic_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    reports: Mapped[list["DiagnosticReport"]] = relationship(
        "DiagnosticReport",
        back_populates="patient",
        cascade="all, delete-orphan",
        order_by="DiagnosticReport.uploaded_at.desc()",
    )


class DiagnosticReport(Base):
    """Metadata and storage reference for diagnostic reports stored outside the DB."""

    __tablename__ = "diagnostic_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    report_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("patients.patient_id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_type: Mapped[str] = mapped_column(String(120), nullable=False)
    lab_reference: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    specimen_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    storage_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    uploaded_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_by_name: Mapped[str] = mapped_column(String(120), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="reports")


class CallSession(Base):
    """Persistent state for voice/telephone sessions including language and verification."""

    __tablename__ = "call_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    caller_phone: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    candidate_patient_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pending_intent: Mapped[str | None] = mapped_column(String(64), nullable=True)
    awaiting_field: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
