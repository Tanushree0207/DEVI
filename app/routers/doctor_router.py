"""Doctor / receiving hospital endpoints for referral tracking and authorised report access."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth import hash_secret, require_role
from app.database import get_db
from app.models import DiagnosticReport, Patient, User
from app.schemas import (
    DoctorDashboardResponse,
    DoctorDashboardStats,
    DoctorPatientDetail,
    DoctorPatientSummary,
    DoctorStatusUpdateRequest,
    PatientCreateRequest,
    ReportSummary,
)
from app.storage import resolve_report_path

router = APIRouter(prefix="/api/doctor", tags=["Doctor Portal"])


def normalize_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return f"+{digits}" if digits else phone.strip()


def _report_to_summary(report: DiagnosticReport) -> ReportSummary:
    return ReportSummary(
        id=report.id,
        report_uid=report.report_uid,
        patient_id=report.patient_id,
        report_type=report.report_type,
        lab_reference=report.lab_reference,
        specimen_date=report.specimen_date,
        notes=report.notes,
        original_filename=report.original_filename,
        storage_reference=report.storage_reference,
        content_type=report.content_type,
        file_size_bytes=report.file_size_bytes,
        uploaded_by_name=report.uploaded_by_name,
        uploaded_at=report.uploaded_at,
    )


def _patient_to_doctor_summary(patient: Patient) -> DoctorPatientSummary:
    latest_at = patient.reports[0].uploaded_at if patient.reports else None
    return DoctorPatientSummary(
        patient_id=patient.patient_id,
        patient_name=patient.patient_name,
        phone_number=patient.phone_number,
        preferred_language=patient.preferred_language,
        referring_hospital=patient.referring_hospital,
        receiving_hospital=patient.receiving_hospital,
        receiving_hospital_contact=patient.receiving_hospital_contact,
        diagnostic_centre=patient.diagnostic_centre,
        referral_date=patient.referral_date,
        appointment_date=patient.appointment_date,
        referral_status=patient.referral_status,
        patient_arrived=patient.patient_arrived,
        arrived_at=patient.arrived_at,
        follow_up_required=patient.follow_up_required,
        follow_up_notes=patient.follow_up_notes,
        clinical_notes=patient.clinical_notes,
        report_count=len(patient.reports),
        latest_report_at=latest_at,
        is_synthetic_demo=patient.is_synthetic_demo,
        updated_at=patient.updated_at,
    )


@router.get("/dashboard", response_model=DoctorDashboardResponse)
def get_doctor_dashboard(
    search: str | None = Query(default=None),
    referral_status: str | None = Query(default=None, alias="status"),
    pending_only: bool = Query(default=False),
    follow_up_only: bool = Query(default=False),
    _: User = Depends(require_role("doctor")),
    db: Session = Depends(get_db),
) -> DoctorDashboardResponse:
    """Return referral summary counts and filtered patient records for hospital doctors."""
    all_patients = db.query(Patient).all()
    total_reports = db.query(DiagnosticReport).count()

    stats = DoctorDashboardStats(
        total_patients=len(all_patients),
        referred_count=sum(1 for p in all_patients if p.referral_status == "Referred"),
        awaiting_report_count=sum(
            1 for p in all_patients if p.referral_status == "Awaiting diagnostic report"
        ),
        report_available_count=sum(1 for p in all_patients if p.referral_status == "Report available"),
        appointment_scheduled_count=sum(
            1 for p in all_patients if p.referral_status == "Appointment scheduled"
        ),
        patient_arrived_count=sum(1 for p in all_patients if p.referral_status == "Patient arrived"),
        follow_up_required_count=sum(
            1 for p in all_patients if p.referral_status == "Follow-up required" or p.follow_up_required
        ),
        total_reports_uploaded=total_reports,
    )

    query = db.query(Patient)
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Patient.patient_id.ilike(term),
                Patient.patient_name.ilike(term),
                Patient.referring_hospital.ilike(term),
            )
        )
    if referral_status and referral_status.strip():
        query = query.filter(Patient.referral_status == referral_status.strip())
    if pending_only:
        query = query.filter(Patient.patient_arrived.is_(False))
    if follow_up_only:
        query = query.filter(
            or_(
                Patient.follow_up_required.is_(True),
                Patient.referral_status == "Follow-up required",
            )
        )

    filtered = query.order_by(Patient.updated_at.desc()).all()
    return DoctorDashboardResponse(
        stats=stats,
        patients=[_patient_to_doctor_summary(p) for p in filtered],
    )


@router.get("/patients", response_model=list[DoctorPatientSummary])
def list_patients_for_doctor(
    search: str | None = Query(default=None),
    referral_status: str | None = Query(default=None, alias="status"),
    _: User = Depends(require_role("doctor")),
    db: Session = Depends(get_db),
) -> list[DoctorPatientSummary]:
    """List or search patients for authorised hospital doctors."""
    query = db.query(Patient)
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Patient.patient_id.ilike(term),
                Patient.patient_name.ilike(term),
            )
        )
    if referral_status and referral_status.strip():
        query = query.filter(Patient.referral_status == referral_status.strip())
    patients = query.order_by(Patient.updated_at.desc()).all()
    return [_patient_to_doctor_summary(p) for p in patients]


@router.post("/patients", response_model=DoctorPatientDetail, status_code=status.HTTP_201_CREATED)
def register_patient(
    payload: PatientCreateRequest,
    _: User = Depends(require_role("doctor")),
    db: Session = Depends(get_db),
) -> DoctorPatientDetail:
    """Register a new synthetic demonstration referral patient in the shared database."""
    normalized_id = payload.patient_id.strip().upper()
    normalized_phone = normalize_phone(payload.phone_number)

    if db.query(Patient).filter(Patient.patient_id == normalized_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Patient ID '{normalized_id}' already exists.",
        )
    if db.query(Patient).filter(Patient.phone_number == normalized_phone).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A patient record with this phone number already exists.",
        )

    patient = Patient(
        patient_id=normalized_id,
        patient_name=payload.patient_name.strip(),
        phone_number=normalized_phone,
        birth_year=payload.birth_year,
        verification_pin_hash=hash_secret(payload.verification_pin),
        preferred_language=payload.preferred_language,
        referring_hospital=payload.referring_hospital.strip(),
        receiving_hospital=payload.receiving_hospital.strip(),
        receiving_hospital_contact=payload.receiving_hospital_contact.strip(),
        diagnostic_centre=payload.diagnostic_centre.strip(),
        referral_date=payload.referral_date,
        appointment_date=payload.appointment_date,
        referral_status=payload.referral_status,
        patient_arrived=(payload.referral_status == "Patient arrived"),
        arrived_at=datetime.now(timezone.utc) if payload.referral_status == "Patient arrived" else None,
        follow_up_required=(payload.referral_status == "Follow-up required"),
        is_synthetic_demo=True,
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)

    summary = _patient_to_doctor_summary(patient)
    return DoctorPatientDetail(
        **summary.model_dump(),
        birth_year=patient.birth_year,
        reports=[],
    )


@router.get("/patients/{patient_id}", response_model=DoctorPatientDetail)
def get_patient_detail_for_doctor(
    patient_id: str,
    _: User = Depends(require_role("doctor")),
    db: Session = Depends(get_db),
) -> DoctorPatientDetail:
    """Return full referral, appointment, arrival, follow-up, and diagnostic report metadata."""
    normalized_id = patient_id.strip().upper()
    patient = db.query(Patient).filter(Patient.patient_id == normalized_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{normalized_id}' was not found.",
        )

    summary = _patient_to_doctor_summary(patient)
    return DoctorPatientDetail(
        **summary.model_dump(),
        birth_year=patient.birth_year,
        reports=[_report_to_summary(r) for r in patient.reports],
    )


@router.patch("/patients/{patient_id}/status", response_model=DoctorPatientDetail)
def update_patient_referral_status(
    patient_id: str,
    payload: DoctorStatusUpdateRequest,
    _: User = Depends(require_role("doctor")),
    db: Session = Depends(get_db),
) -> DoctorPatientDetail:
    """Update referral status, hospital arrival, appointment date, or coordinator follow-up flags."""
    normalized_id = patient_id.strip().upper()
    patient = db.query(Patient).filter(Patient.patient_id == normalized_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{normalized_id}' was not found.",
        )

    if payload.referral_status is not None:
        patient.referral_status = payload.referral_status
        if payload.referral_status == "Patient arrived" and payload.patient_arrived is None:
            patient.patient_arrived = True
            if not patient.arrived_at:
                patient.arrived_at = datetime.now(timezone.utc)
        if payload.referral_status == "Follow-up required" and payload.follow_up_required is None:
            patient.follow_up_required = True

    if payload.patient_arrived is not None:
        patient.patient_arrived = payload.patient_arrived
        if payload.patient_arrived:
            if not patient.arrived_at:
                patient.arrived_at = datetime.now(timezone.utc)
            if payload.referral_status is None:
                patient.referral_status = "Patient arrived"
        else:
            patient.arrived_at = None

    if payload.follow_up_required is not None:
        patient.follow_up_required = payload.follow_up_required
        if payload.follow_up_required and payload.referral_status is None and not patient.patient_arrived:
            patient.referral_status = "Follow-up required"

    if payload.follow_up_notes is not None:
        patient.follow_up_notes = payload.follow_up_notes.strip()

    if payload.clinical_notes is not None:
        patient.clinical_notes = payload.clinical_notes.strip()

    if payload.clear_appointment_date:
        patient.appointment_date = None
    elif payload.appointment_date is not None:
        patient.appointment_date = payload.appointment_date
        if payload.referral_status is None and patient.referral_status in (
            "Referred",
            "Awaiting diagnostic report",
            "Report available",
        ):
            patient.referral_status = "Appointment scheduled"

    if payload.receiving_hospital is not None:
        patient.receiving_hospital = payload.receiving_hospital.strip()

    db.commit()
    db.refresh(patient)

    summary = _patient_to_doctor_summary(patient)
    return DoctorPatientDetail(
        **summary.model_dump(),
        birth_year=patient.birth_year,
        reports=[_report_to_summary(r) for r in patient.reports],
    )


@router.get("/reports/{report_id}/file")
def download_or_view_report_file(
    report_id: int,
    download: bool = Query(default=False),
    _: User = Depends(require_role("doctor")),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Serve an authorised diagnostic report file only to authenticated hospital doctors."""
    report = db.query(DiagnosticReport).filter(DiagnosticReport.id == report_id).first()
    if not report:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Diagnostic report record not found.",
        )

    file_path = resolve_report_path(report.stored_filename)
    disposition = "attachment" if download else "inline"
    safe_name = report.original_filename.replace('"', "")

    return FileResponse(
        path=str(file_path),
        media_type=report.content_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
