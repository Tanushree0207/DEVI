"""Pydantic schemas for portal authentication, role-scoped patient views, and voice queries."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models import REFERRAL_STATUSES


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=4, max_length=128)
    expected_role: Literal["diagnostic", "doctor"] | None = None


class UserProfile(BaseModel):
    id: int
    username: str
    full_name: str
    role: Literal["diagnostic", "doctor"]
    facility_name: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfile


class ReportSummary(BaseModel):
    id: int
    report_uid: str
    patient_id: str
    report_type: str
    lab_reference: str
    specimen_date: date | None
    notes: str
    original_filename: str
    storage_reference: str
    content_type: str
    file_size_bytes: int
    uploaded_by_name: str
    uploaded_at: datetime


class DiagnosticPatientSummary(BaseModel):
    """Minimal patient record exposed to diagnostic staff to confirm identity before upload."""

    patient_id: str
    patient_name: str
    preferred_language: str
    referring_hospital: str
    diagnostic_centre: str
    referral_status: str
    report_count: int
    reports: list[ReportSummary]
    is_synthetic_demo: bool = True


class ReportUploadResponse(BaseModel):
    message: str
    linked_patient_id: str
    updated_referral_status: str
    report: ReportSummary


class PatientCreateRequest(BaseModel):
    patient_id: str = Field(..., pattern=r"^DEVI-[A-Za-z0-9_-]{3,20}$")
    patient_name: str = Field(..., min_length=2, max_length=140)
    phone_number: str = Field(..., min_length=10, max_length=20)
    birth_year: int = Field(..., ge=1920, le=2015)
    verification_pin: str = Field(..., pattern=r"^\d{4}$")
    preferred_language: Literal["en", "kn"] = "en"
    referring_hospital: str = Field(..., min_length=2, max_length=200)
    receiving_hospital: str = Field(..., min_length=2, max_length=200)
    receiving_hospital_contact: str = Field(default="", max_length=180)
    diagnostic_centre: str = Field(default="", max_length=200)
    referral_date: date
    appointment_date: date | None = None
    referral_status: str = "Referred"

    @field_validator("referral_status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in REFERRAL_STATUSES:
            raise ValueError(f"referral_status must be one of {REFERRAL_STATUSES}")
        return value


class DoctorPatientSummary(BaseModel):
    patient_id: str
    patient_name: str
    phone_number: str
    preferred_language: str
    referring_hospital: str
    receiving_hospital: str
    receiving_hospital_contact: str
    diagnostic_centre: str
    referral_date: date
    appointment_date: date | None
    referral_status: str
    patient_arrived: bool
    arrived_at: datetime | None
    follow_up_required: bool
    follow_up_notes: str
    clinical_notes: str
    report_count: int
    latest_report_at: datetime | None
    is_synthetic_demo: bool
    updated_at: datetime


class DoctorPatientDetail(DoctorPatientSummary):
    birth_year: int
    reports: list[ReportSummary]


class DoctorStatusUpdateRequest(BaseModel):
    referral_status: str | None = None
    patient_arrived: bool | None = None
    follow_up_required: bool | None = None
    follow_up_notes: str | None = Field(default=None, max_length=2000)
    clinical_notes: str | None = Field(default=None, max_length=2000)
    appointment_date: date | None = None
    clear_appointment_date: bool = False
    receiving_hospital: str | None = Field(default=None, min_length=2, max_length=200)

    @field_validator("referral_status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is not None and value not in REFERRAL_STATUSES:
            raise ValueError(f"referral_status must be one of {REFERRAL_STATUSES}")
        return value


class DoctorDashboardStats(BaseModel):
    total_patients: int
    referred_count: int
    awaiting_report_count: int
    report_available_count: int
    appointment_scheduled_count: int
    patient_arrived_count: int
    follow_up_required_count: int
    total_reports_uploaded: int


class DoctorDashboardResponse(BaseModel):
    stats: DoctorDashboardStats
    patients: list[DoctorPatientSummary]


class VoiceVerifyRequest(BaseModel):
    session_id: str = Field(..., min_length=3, max_length=128)
    patient_id: str | None = None
    phone_number: str | None = None
    verification_code: str = Field(..., min_length=4, max_length=10)
    language: Literal["en", "kn"] = "en"


class VoicePatientQueryRequest(BaseModel):
    session_id: str = Field(..., min_length=3, max_length=128)
    query_type: Literal["summary", "report", "referral", "appointment"] = "summary"
    language: Literal["en", "kn"] = "en"
