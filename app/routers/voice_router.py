"""Voice assistant patient verification and database-backed query endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CallSession, Patient
from app.schemas import VoicePatientQueryRequest, VoiceVerifyRequest
from app.voice_service import (
    MAX_VERIFICATION_ATTEMPTS,
    _verify_patient_code,
    build_authorised_response,
    get_or_create_call_session,
    normalize_phone_digits,
)

router = APIRouter(prefix="/api/voice", tags=["Voice Patient Lookup"])


@router.post("/verify")
def verify_voice_caller(
    payload: VoiceVerifyRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Verify caller identity using Patient ID or registered phone + PIN/birth year."""
    session = get_or_create_call_session(
        db,
        payload.session_id,
        language=payload.language,
        caller_phone=payload.phone_number,
    )

    if session.failed_attempts >= MAX_VERIFICATION_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verification locked after multiple unsuccessful attempts. General guidance only.",
        )

    patient: Patient | None = None
    if payload.patient_id:
        patient = (
            db.query(Patient)
            .filter(Patient.patient_id == payload.patient_id.strip().upper())
            .first()
        )
    elif payload.phone_number:
        norm = normalize_phone_digits(payload.phone_number)
        patient = db.query(Patient).filter(Patient.phone_number == norm).first()
    elif session.candidate_patient_id:
        patient = (
            db.query(Patient)
            .filter(Patient.patient_id == session.candidate_patient_id)
            .first()
        )

    if not patient or not _verify_patient_code(patient, payload.verification_code):
        session.failed_attempts += 1
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identity verification failed. Sensitive patient information remains protected.",
        )

    session.candidate_patient_id = patient.patient_id
    session.verified = True
    session.awaiting_field = None
    db.commit()

    return {
        "verified": True,
        "patient_id": patient.patient_id,
        "preferred_language": patient.preferred_language,
        "message": build_authorised_response(patient, "summary", payload.language),
    }


@router.post("/patient-query")
def query_verified_patient_record(
    payload: VoicePatientQueryRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Retrieve authorised referral or report availability for a verified voice session."""
    session = db.query(CallSession).filter(CallSession.session_id == payload.session_id).first()
    if not session or not session.verified or not session.candidate_patient_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Caller identity is not verified. General guidance only.",
        )

    patient = db.query(Patient).filter(Patient.patient_id == session.candidate_patient_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    latest_report = patient.reports[0] if patient.reports else None
    return {
        "verified": True,
        "patient_id": patient.patient_id,
        "referral_status": patient.referral_status,
        "referring_hospital": patient.referring_hospital,
        "receiving_hospital": patient.receiving_hospital,
        "appointment_date": patient.appointment_date.isoformat() if patient.appointment_date else None,
        "report_available": latest_report is not None,
        "report_count": len(patient.reports),
        "latest_report_uploaded_at": (
            latest_report.uploaded_at.isoformat() if latest_report else None
        ),
        "patient_arrived": patient.patient_arrived,
        "follow_up_required": patient.follow_up_required,
        "spoken_response": build_authorised_response(patient, payload.query_type, payload.language),
    }
