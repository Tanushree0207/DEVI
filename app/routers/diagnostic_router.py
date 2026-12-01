"""Diagnostic staff endpoints: minimal patient lookup and secure report uploads."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.auth import require_role
from app.database import get_db
from app.models import DiagnosticReport, Patient, User
from app.schemas import DiagnosticPatientSummary, ReportSummary, ReportUploadResponse
from app.storage import save_diagnostic_report_file

router = APIRouter(prefix="/api/diagnostic", tags=["Diagnostic Portal"])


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


@router.get("/patients/{patient_id}", response_model=DiagnosticPatientSummary)
def lookup_patient_for_diagnostic(
    patient_id: str,
    _: User = Depends(require_role("diagnostic")),
    db: Session = Depends(get_db),
) -> DiagnosticPatientSummary:
    """Return only the minimum patient fields required by diagnostic staff to verify identity."""
    normalized_id = patient_id.strip().upper()
    patient = db.query(Patient).filter(Patient.patient_id == normalized_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{normalized_id}' was not found.",
        )

    reports = [_report_to_summary(r) for r in patient.reports]
    return DiagnosticPatientSummary(
        patient_id=patient.patient_id,
        patient_name=patient.patient_name,
        preferred_language=patient.preferred_language,
        referring_hospital=patient.referring_hospital,
        diagnostic_centre=patient.diagnostic_centre,
        referral_status=patient.referral_status,
        report_count=len(reports),
        reports=reports,
        is_synthetic_demo=patient.is_synthetic_demo,
    )


@router.post("/reports/upload", response_model=ReportUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_diagnostic_report(
    patient_id: str = Form(...),
    report_type: str = Form(...),
    lab_reference: str = Form(""),
    specimen_date: str = Form(""),
    notes: str = Form(""),
    file: UploadFile = File(...),
    current_user: User = Depends(require_role("diagnostic")),
    db: Session = Depends(get_db),
) -> ReportUploadResponse:
    """Upload a PDF/image diagnostic report and associate its metadata with a verified patient ID."""
    normalized_id = patient_id.strip().upper()
    patient = db.query(Patient).filter(Patient.patient_id == normalized_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{normalized_id}' was not found.",
        )

    clean_report_type = report_type.strip()
    if len(clean_report_type) < 2 or len(clean_report_type) > 120:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Report type must be between 2 and 120 characters.",
        )

    parsed_specimen_date: date | None = None
    if specimen_date.strip():
        try:
            parsed_specimen_date = date.fromisoformat(specimen_date.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Specimen date must use YYYY-MM-DD format.",
            ) from exc

    saved = await save_diagnostic_report_file(file)

    report = DiagnosticReport(
        report_uid=saved["report_uid"],
        patient_id=patient.patient_id,
        report_type=clean_report_type,
        lab_reference=lab_reference.strip()[:80],
        specimen_date=parsed_specimen_date,
        notes=notes.strip()[:500],
        original_filename=saved["original_filename"],
        stored_filename=saved["stored_filename"],
        storage_reference=saved["storage_reference"],
        content_type=saved["content_type"],
        file_size_bytes=saved["file_size_bytes"],
        uploaded_by_user_id=current_user.id,
        uploaded_by_name=current_user.full_name,
    )
    db.add(report)

    if patient.referral_status in ("Referred", "Awaiting diagnostic report"):
        patient.referral_status = "Report available"

    db.commit()
    db.refresh(report)
    db.refresh(patient)

    return ReportUploadResponse(
        message=f"Report successfully linked to patient {patient.patient_id}.",
        linked_patient_id=patient.patient_id,
        updated_referral_status=patient.referral_status,
        report=_report_to_summary(report),
    )


@router.get("/reports", response_model=list[ReportSummary])
def list_diagnostic_reports(
    patient_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    _: User = Depends(require_role("diagnostic")),
    db: Session = Depends(get_db),
) -> list[ReportSummary]:
    """List uploaded diagnostic report metadata for confirmation and audit history."""
    query = db.query(DiagnosticReport)
    if patient_id:
        query = query.filter(DiagnosticReport.patient_id == patient_id.strip().upper())
    reports = query.order_by(DiagnosticReport.uploaded_at.desc()).limit(limit).all()
    return [_report_to_summary(r) for r in reports]
