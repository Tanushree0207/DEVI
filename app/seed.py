"""Idempotent synthetic demonstration database and sample report seeding."""

from __future__ import annotations

import logging
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.auth import hash_secret
from app.config import APP_ENV, BASE_DIR, SEED_DEMO_DATA, UPLOAD_DIR
from app.models import DiagnosticReport, Patient, User

logger = logging.getLogger("devi.seed")


def _read_example_env_value(key: str) -> str:
    """Read a non-production demo placeholder from .env.example when APP_ENV is demo."""
    example_path = BASE_DIR / ".env.example"
    if not example_path.exists():
        return ""
    for line in example_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        if k.strip() == key:
            return v.strip()
    return ""


def _resolve_demo_password(env_key: str) -> str:
    val = os.getenv(env_key, "").strip()
    if val:
        return val
    if APP_ENV == "production":
        return ""
    return _read_example_env_value(env_key)


def _create_sample_pdf_bytes(title: str, patient_id: str, lab_ref: str) -> bytes:
    """Generate a valid minimal single-page synthetic PDF document for demo viewing."""
    text_lines = [
        "D.E.V.I. SYNTHETIC DEMONSTRATION REPORT",
        "FOR PROTOTYPE TESTING ONLY - NOT A REAL MEDICAL RECORD",
        f"Patient ID: {patient_id}",
        f"Document: {title}",
        f"Lab Reference: {lab_ref}",
        "Clinical Evaluation: Pending authorised clinician review at receiving hospital.",
    ]
    stream_ops = ["BT", "/F1 12 Tf", "50 740 Td", "18 TL"]
    for idx, line in enumerate(text_lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            stream_ops.append(f"({escaped}) Tj")
        else:
            stream_ops.append(f"T* ({escaped}) Tj")
    stream_ops.append("ET")
    stream_data = "\n".join(stream_ops).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


def seed_demo_data(db: Session) -> None:
    """Seed synthetic demo staff accounts, patients, and sample reports if missing."""
    if not SEED_DEMO_DATA:
        return

    # 1. Seed demo portal users (Diagnostic + Doctor)
    diag_user = db.query(User).filter(User.username == "diag.asha").first()
    if not diag_user:
        diag_pwd = _resolve_demo_password("DEMO_DIAGNOSTIC_PASSWORD")
        if diag_pwd:
            diag_user = User(
                username="diag.asha",
                full_name="Asha Kulkarni (Demo Lab Technician)",
                role="diagnostic",
                facility_name="Bengaluru District Diagnostic Centre (Demo)",
                password_hash=hash_secret(diag_pwd),
                is_active=True,
            )
            db.add(diag_user)
            db.flush()
        else:
            logger.warning("Skipping diagnostic demo user seed: DEMO_DIAGNOSTIC_PASSWORD not configured.")

    doctor_user = db.query(User).filter(User.username == "dr.kavya").first()
    if not doctor_user:
        doc_pwd = _resolve_demo_password("DEMO_DOCTOR_PASSWORD")
        if doc_pwd:
            doctor_user = User(
                username="dr.kavya",
                full_name="Dr. Kavya Murthy (Demo Gynecologic Oncologist)",
                role="doctor",
                facility_name="State Referral Oncology Hospital, Bengaluru (Demo)",
                password_hash=hash_secret(doc_pwd),
                is_active=True,
            )
            db.add(doctor_user)
            db.flush()
        else:
            logger.warning("Skipping doctor demo user seed: DEMO_DOCTOR_PASSWORD not configured.")

    # 2. Seed synthetic demonstration patients across all 6 statuses
    today = date.today()
    demo_patients = [
        {
            "patient_id": "DEVI-1001",
            "patient_name": "Lakshmi Devi (Demo)",
            "phone_number": "+919000001001",
            "birth_year": 1978,
            "pin": "1122",
            "preferred_language": "kn",
            "referring_hospital": "Kanakapura Taluk PHC (Demo)",
            "receiving_hospital": "State Referral Oncology Hospital, Bengaluru (Demo)",
            "receiving_hospital_contact": "Referral Desk: 080-2600-1001 (Demo)",
            "diagnostic_centre": "Bengaluru District Diagnostic Centre (Demo)",
            "referral_date": today - timedelta(days=5),
            "appointment_date": None,
            "referral_status": "Awaiting diagnostic report",
            "patient_arrived": False,
            "arrived_at": None,
            "follow_up_required": False,
            "follow_up_notes": "",
            "clinical_notes": "Synthetic demo case: VIA screening positive at PHC; awaiting cytology upload.",
        },
        {
            "patient_id": "DEVI-1002",
            "patient_name": "Meenakshi Gowda (Demo)",
            "phone_number": "+919000001002",
            "birth_year": 1982,
            "pin": "2233",
            "preferred_language": "en",
            "referring_hospital": "Mandya Community Health Centre (Demo)",
            "receiving_hospital": "State Referral Oncology Hospital, Bengaluru (Demo)",
            "receiving_hospital_contact": "Referral Desk: 080-2600-1001 (Demo)",
            "diagnostic_centre": "Bengaluru District Diagnostic Centre (Demo)",
            "referral_date": today - timedelta(days=9),
            "appointment_date": today + timedelta(days=4),
            "referral_status": "Report available",
            "patient_arrived": False,
            "arrived_at": None,
            "follow_up_required": False,
            "follow_up_notes": "",
            "clinical_notes": "Synthetic demo case: Cytology report uploaded; ready for clinician appointment review.",
        },
        {
            "patient_id": "DEVI-1003",
            "patient_name": "Kavitha Rao (Demo)",
            "phone_number": "+919000001003",
            "birth_year": 1975,
            "pin": "3344",
            "preferred_language": "kn",
            "referring_hospital": "Tumakuru District Hospital (Demo)",
            "receiving_hospital": "State Referral Oncology Hospital, Bengaluru (Demo)",
            "receiving_hospital_contact": "Referral Desk: 080-2600-1001 (Demo)",
            "diagnostic_centre": "Bengaluru District Diagnostic Centre (Demo)",
            "referral_date": today - timedelta(days=12),
            "appointment_date": today + timedelta(days=2),
            "referral_status": "Appointment scheduled",
            "patient_arrived": False,
            "arrived_at": None,
            "follow_up_required": False,
            "follow_up_notes": "",
            "clinical_notes": "Synthetic demo case: Colposcopy appointment confirmed at Gynecology OPD.",
        },
        {
            "patient_id": "DEVI-1004",
            "patient_name": "Shanthamma Patil (Demo)",
            "phone_number": "+919000001004",
            "birth_year": 1969,
            "pin": "4455",
            "preferred_language": "kn",
            "referring_hospital": "Ramanagara Sub-District Hospital (Demo)",
            "receiving_hospital": "State Referral Oncology Hospital, Bengaluru (Demo)",
            "receiving_hospital_contact": "Referral Desk: 080-2600-1001 (Demo)",
            "diagnostic_centre": "Bengaluru District Diagnostic Centre (Demo)",
            "referral_date": today - timedelta(days=2),
            "appointment_date": None,
            "referral_status": "Referred",
            "patient_arrived": False,
            "arrived_at": None,
            "follow_up_required": False,
            "follow_up_notes": "",
            "clinical_notes": "Synthetic demo case: Newly referred after primary screening; diagnostic visit pending.",
        },
        {
            "patient_id": "DEVI-1005",
            "patient_name": "Radha Nair (Demo)",
            "phone_number": "+919000001005",
            "birth_year": 1986,
            "pin": "5566",
            "preferred_language": "en",
            "referring_hospital": "Kolar District CHC (Demo)",
            "receiving_hospital": "State Referral Oncology Hospital, Bengaluru (Demo)",
            "receiving_hospital_contact": "Referral Desk: 080-2600-1001 (Demo)",
            "diagnostic_centre": "Bengaluru District Diagnostic Centre (Demo)",
            "referral_date": today - timedelta(days=16),
            "appointment_date": today,
            "referral_status": "Patient arrived",
            "patient_arrived": True,
            "arrived_at": datetime.now(timezone.utc) - timedelta(hours=3),
            "follow_up_required": False,
            "follow_up_notes": "",
            "clinical_notes": "Synthetic demo case: Patient checked in at receiving hospital OPD.",
        },
        {
            "patient_id": "DEVI-1006",
            "patient_name": "Parvati Shetty (Demo)",
            "phone_number": "+919000001006",
            "birth_year": 1973,
            "pin": "6677",
            "preferred_language": "kn",
            "referring_hospital": "Chikkaballapur PHC (Demo)",
            "receiving_hospital": "State Referral Oncology Hospital, Bengaluru (Demo)",
            "receiving_hospital_contact": "Referral Desk: 080-2600-1001 (Demo)",
            "diagnostic_centre": "Bengaluru District Diagnostic Centre (Demo)",
            "referral_date": today - timedelta(days=21),
            "appointment_date": today - timedelta(days=3),
            "referral_status": "Follow-up required",
            "patient_arrived": False,
            "arrived_at": None,
            "follow_up_required": True,
            "follow_up_notes": "Missed scheduled appointment; ASHA coordinator call requested.",
            "clinical_notes": "Synthetic demo case: Report uploaded; patient missed initial OPD slot.",
        },
    ]

    for item in demo_patients:
        existing = db.query(Patient).filter(Patient.patient_id == item["patient_id"]).first()
        if not existing:
            patient = Patient(
                patient_id=item["patient_id"],
                patient_name=item["patient_name"],
                phone_number=item["phone_number"],
                birth_year=item["birth_year"],
                verification_pin_hash=hash_secret(item["pin"]),
                preferred_language=item["preferred_language"],
                referring_hospital=item["referring_hospital"],
                receiving_hospital=item["receiving_hospital"],
                receiving_hospital_contact=item["receiving_hospital_contact"],
                diagnostic_centre=item["diagnostic_centre"],
                referral_date=item["referral_date"],
                appointment_date=item["appointment_date"],
                referral_status=item["referral_status"],
                patient_arrived=item["patient_arrived"],
                arrived_at=item["arrived_at"],
                follow_up_required=item["follow_up_required"],
                follow_up_notes=item["follow_up_notes"],
                clinical_notes=item["clinical_notes"],
                is_synthetic_demo=True,
            )
            db.add(patient)

    db.flush()

    # 3. Seed sample diagnostic report files for DEVI-1002, DEVI-1003, DEVI-1006 if none exist
    sample_reports = [
        ("DEVI-1002", "Pap Smear Cytology", "DEMO-LAB-2002", today - timedelta(days=3)),
        ("DEVI-1003", "HPV DNA Screening", "DEMO-LAB-2003", today - timedelta(days=6)),
        ("DEVI-1006", "Colposcopy Biopsy", "DEMO-LAB-2006", today - timedelta(days=8)),
    ]

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    uploader_name = diag_user.full_name if diag_user else "Demo Diagnostic Staff"
    uploader_id = diag_user.id if diag_user else None

    for pid, rtype, lab_ref, sdate in sample_reports:
        has_report = db.query(DiagnosticReport).filter(DiagnosticReport.patient_id == pid).first()
        if has_report:
            continue
        report_uid = uuid.uuid4().hex
        stored_name = f"{report_uid}.pdf"
        pdf_bytes = _create_sample_pdf_bytes(rtype, pid, lab_ref)
        (UPLOAD_DIR / stored_name).write_bytes(pdf_bytes)

        db.add(
            DiagnosticReport(
                report_uid=report_uid,
                patient_id=pid,
                report_type=rtype,
                lab_reference=lab_ref,
                specimen_date=sdate,
                notes="Synthetic demonstration diagnostic report file.",
                original_filename=f"{pid.lower()}_{rtype.lower().replace(' ', '_')}.pdf",
                stored_filename=stored_name,
                storage_reference=f"reports/{stored_name}",
                content_type="application/pdf",
                file_size_bytes=len(pdf_bytes),
                uploaded_by_user_id=uploader_id,
                uploaded_by_name=uploader_name,
            )
        )

    db.commit()
