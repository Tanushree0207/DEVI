"""Automated integration tests for D.E.V.I. portal, shared database, and voice workflows."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Configure an isolated SQLite DB and upload directory per test module/session."""
    db_file = tmp_path / "test_devi.db"
    upload_dir = tmp_path / "uploads"
    data_dir = tmp_path / "data"
    twilio_dir = tmp_path / "twilio_audio"

    monkeypatch.setenv("DEVI_SKIP_WHISPER_PRELOAD", "true")
    monkeypatch.setenv("DEVI_DATA_DIR", str(data_dir))
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("TWILIO_AUDIO_DIR", str(twilio_dir))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-only-ephemeral-signing-key-0123456789abcdef")
    monkeypatch.setenv("SEED_DEMO_DATA", "true")
    monkeypatch.setenv("DEMO_DIAGNOSTIC_PASSWORD", "TestDiagPass#2026")
    monkeypatch.setenv("DEMO_DOCTOR_PASSWORD", "TestDocPass#2026")
    # Clear external keys in isolated unit tests unless explicitly testing mocks
    monkeypatch.setenv("SARVAM_API_KEY", "")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT_KN", "")

    # Reload app modules so they pick up the isolated environment
    for mod_name in list(sys.modules):
        if mod_name == "app" or mod_name.startswith("app."):
            del sys.modules[mod_name]

    import app.main as main_mod

    importlib.reload(main_mod)
    return {
        "app": main_mod.app,
        "db_file": db_file,
        "upload_dir": upload_dir,
        "main_mod": main_mod,
    }


@pytest.fixture()
def client(isolated_env):
    with TestClient(isolated_env["app"]) as test_client:
        yield test_client


def _login(client: TestClient, username: str, password: str, expected_role: str) -> str:
    res = client.post(
        "/api/auth/login",
        json={
            "username": username,
            "password": password,
            "expected_role": expected_role,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _minimal_pdf(text: str = "Synthetic Test Lab Report") -> bytes:
    return (
        b"%PDF-1.4\n1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
        b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>endobj\n"
        + f"% {text}\n".encode("ascii")
        + b"%%EOF\n"
    )


def test_existing_website_and_portal_load(client: TestClient):
    home = client.get("/")
    assert home.status_code == 200
    assert "DEVI" in home.text
    assert "/portal" in home.text

    portal = client.get("/portal")
    assert portal.status_code == 200
    assert "Diagnostic Staff Login" in portal.text
    assert "Doctor / Hospital Staff Login" in portal.text

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "OK"
    assert body["database"] == "connected"


def test_role_authentication_and_rbac_enforcement(client: TestClient):
    # Wrong role tab rejected
    wrong_tab = client.post(
        "/api/auth/login",
        json={
            "username": "diag.asha",
            "password": "TestDiagPass#2026",
            "expected_role": "doctor",
        },
    )
    assert wrong_tab.status_code == 403

    diag_token = _login(client, "diag.asha", "TestDiagPass#2026", "diagnostic")
    doc_token = _login(client, "dr.kavya", "TestDocPass#2026", "doctor")

    # Unauthenticated blocked
    assert client.get("/api/diagnostic/patients/DEVI-1001").status_code == 401
    assert client.get("/api/doctor/dashboard").status_code == 401

    # Diagnostic staff blocked from doctor endpoints
    diag_headers = {"Authorization": f"Bearer {diag_token}"}
    assert client.get("/api/doctor/dashboard", headers=diag_headers).status_code == 403
    assert client.get("/api/doctor/patients/DEVI-1001", headers=diag_headers).status_code == 403
    assert (
        client.patch(
            "/api/doctor/patients/DEVI-1001/status",
            json={"referral_status": "Patient arrived"},
            headers=diag_headers,
        ).status_code
        == 403
    )

    # Doctor blocked from diagnostic upload endpoint
    doc_headers = {"Authorization": f"Bearer {doc_token}"}
    assert client.get("/api/diagnostic/patients/DEVI-1001", headers=doc_headers).status_code == 403

    # Diagnostic lookup exposes ONLY minimal identity fields (no clinical_notes, phone_number, birth_year)
    diag_lookup = client.get("/api/diagnostic/patients/DEVI-1001", headers=diag_headers)
    assert diag_lookup.status_code == 200
    payload = diag_lookup.json()
    assert payload["patient_id"] == "DEVI-1001"
    assert "clinical_notes" not in payload
    assert "follow_up_notes" not in payload
    assert "phone_number" not in payload
    assert "birth_year" not in payload


def test_diagnostic_upload_to_doctor_review_and_file_security(client: TestClient, isolated_env):
    diag_token = _login(client, "diag.asha", "TestDiagPass#2026", "diagnostic")
    doc_token = _login(client, "dr.kavya", "TestDocPass#2026", "doctor")
    diag_headers = {"Authorization": f"Bearer {diag_token}"}
    doc_headers = {"Authorization": f"Bearer {doc_token}"}

    # Reject fake PDF content
    bad_upload = client.post(
        "/api/diagnostic/reports/upload",
        headers=diag_headers,
        data={"patient_id": "DEVI-1001", "report_type": "Pap Smear Cytology"},
        files={"file": ("malware.pdf", b"NOT_A_REAL_PDF_SCRIPT", "application/pdf")},
    )
    assert bad_upload.status_code == 400

    # Valid PDF upload for DEVI-1001 (initially Awaiting diagnostic report)
    pdf_bytes = _minimal_pdf("DEVI-1001 Cytology")
    upload_res = client.post(
        "/api/diagnostic/reports/upload",
        headers=diag_headers,
        data={
            "patient_id": "DEVI-1001",
            "report_type": "Pap Smear Cytology",
            "lab_reference": "LAB-9901",
            "specimen_date": "2026-11-30",
            "notes": "Synthetic upload test",
        },
        files={"file": ("devi_1001_cytology.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_res.status_code == 201, upload_res.text
    up_data = upload_res.json()
    assert up_data["linked_patient_id"] == "DEVI-1001"
    assert up_data["updated_referral_status"] == "Report available"
    report_id = up_data["report"]["id"]
    stored_ref = up_data["report"]["storage_reference"]

    # Stored file must NOT be exposed under /static
    assert client.get(f"/static/{stored_ref}").status_code == 404

    # Diagnostic cannot download doctor report file
    assert client.get(f"/api/doctor/reports/{report_id}/file", headers=diag_headers).status_code == 403

    # Doctor searches DEVI-1001, sees report, downloads authorised file, and updates status
    doc_patient = client.get("/api/doctor/patients/DEVI-1001", headers=doc_headers)
    assert doc_patient.status_code == 200
    assert doc_patient.json()["report_count"] == 1
    assert doc_patient.json()["reports"][0]["lab_reference"] == "LAB-9901"

    file_res = client.get(f"/api/doctor/reports/{report_id}/file", headers=doc_headers)
    assert file_res.status_code == 200
    assert file_res.content == pdf_bytes

    patch_res = client.patch(
        "/api/doctor/patients/DEVI-1001/status",
        headers=doc_headers,
        json={
            "referral_status": "Appointment scheduled",
            "appointment_date": "2026-12-10",
            "follow_up_required": True,
            "follow_up_notes": "Call patient 1 day prior",
        },
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["referral_status"] == "Appointment scheduled"
    assert patch_res.json()["follow_up_required"] is True

    # Mark patient arrived
    arrived_res = client.patch(
        "/api/doctor/patients/DEVI-1001/status",
        headers=doc_headers,
        json={"patient_arrived": True},
    )
    assert arrived_res.status_code == 200
    assert arrived_res.json()["patient_arrived"] is True
    assert arrived_res.json()["referral_status"] == "Patient arrived"


def test_voice_verification_security_and_database_integration(client: TestClient):
    diag_token = _login(client, "diag.asha", "TestDiagPass#2026", "diagnostic")
    diag_headers = {"Authorization": f"Bearer {diag_token}"}

    # 1. Unverified caller asking about report must NOT get report availability
    s1 = "voice-test-unverified"
    r1 = client.post(
        "/chat",
        json={"message": "Amma, has my report arrived?", "session_id": s1, "language": "en"},
    )
    assert r1.status_code == 200
    assert r1.json()["verified"] is False
    assert "Patient ID" in r1.json()["devi_response"]

    # Providing ONLY Patient ID still must NOT disclose report status
    r2 = client.post(
        "/chat",
        json={"message": "My ID is DEVI-1001", "session_id": s1, "language": "en"},
    )
    assert r2.status_code == 200
    assert r2.json()["verified"] is False
    assert "PIN" in r2.json()["devi_response"]

    # Wrong PIN fails verification and locks after 3 attempts
    for _ in range(3):
        bad = client.post(
            "/chat",
            json={"message": "9999", "session_id": s1, "language": "en"},
        )
        assert bad.status_code == 200
        assert bad.json()["verified"] is False
    assert "general guidance" in bad.json()["devi_response"].lower()

    # 2. Verified caller for DEVI-1001 (initially NO report uploaded -> "Not yet amma")
    s2 = "voice-test-devi-1001"
    client.post(
        "/chat",
        json={"message": "My ID is DEVI-1001", "session_id": s2, "language": "en"},
    )
    client.post(
        "/chat",
        json={"message": "1122", "session_id": s2, "language": "en"},
    )
    before_upload = client.post(
        "/chat",
        json={"message": "Has my report arrived?", "session_id": s2, "language": "en"},
    )
    assert before_upload.status_code == 200
    assert before_upload.json()["verified"] is True
    assert "not yet" in before_upload.json()["devi_response"].lower()

    # 3. Diagnostic uploads report -> SAME voice session immediately reflects DB update!
    client.post(
        "/api/diagnostic/reports/upload",
        headers=diag_headers,
        data={"patient_id": "DEVI-1001", "report_type": "Pap Smear Cytology"},
        files={"file": ("report.pdf", _minimal_pdf(), "application/pdf")},
    )
    after_upload = client.post(
        "/chat",
        json={"message": "Has my report arrived?", "session_id": s2, "language": "en"},
    )
    assert after_upload.status_code == 200
    assert "yes amma" in after_upload.json()["devi_response"].lower()
    assert "uploaded" in after_upload.json()["devi_response"].lower()

    # 4. Kannada flow on verified session for DEVI-1002
    s3 = "voice-test-kn"
    client.post(
        "/chat",
        json={"message": "DEVI-1002", "session_id": s3, "language": "kn"},
    )
    kn_verify = client.post(
        "/chat",
        json={"message": "2233", "session_id": s3, "language": "kn"},
    )
    assert kn_verify.status_code == 200
    assert kn_verify.json()["verified"] is True
    kn_rep = client.post(
        "/chat",
        json={"message": "ನನ್ನ ವರದಿ ಬಂದಿದೆಯೇ?", "session_id": s3, "language": "kn"},
    )
    assert kn_rep.status_code == 200
    assert "ಹೌದು ಅಮ್ಮಾ" in kn_rep.json()["devi_response"]

    # 5. Forgotten Patient ID recovery via registered phone + birth year
    s4 = "voice-test-forgot-id"
    forgot_r = client.post(
        "/chat",
        json={"message": "I forgot my patient ID", "session_id": s4, "language": "en"},
    )
    assert forgot_r.json()["verified"] is False
    phone_r = client.post(
        "/chat",
        json={"message": "My phone number is 9000001003", "session_id": s4, "language": "en"},
    )
    assert phone_r.json()["verified"] is False
    pin_r = client.post(
        "/chat",
        json={"message": "1975", "session_id": s4, "language": "en"},
    )
    assert pin_r.json()["verified"] is True
    assert "DEVI-1003" in pin_r.json()["devi_response"]

    # 6. Dedicated /api/voice/verify and /api/voice/patient-query endpoints
    unverified_q = client.post(
        "/api/voice/patient-query",
        json={"session_id": "unknown-session", "query_type": "report", "language": "en"},
    )
    assert unverified_q.status_code == 403

    api_v = client.post(
        "/api/voice/verify",
        json={
            "session_id": "api-voice-1",
            "patient_id": "DEVI-1002",
            "verification_code": "2233",
            "language": "en",
        },
    )
    assert api_v.status_code == 200
    assert api_v.json()["verified"] is True

    api_q = client.post(
        "/api/voice/patient-query",
        json={"session_id": "api-voice-1", "query_type": "report", "language": "en"},
    )
    assert api_q.status_code == 200
    assert api_q.json()["report_available"] is True


def test_twilio_english_and_kannada_call_flow_and_persistence(client: TestClient, isolated_env):
    # Initial incoming call offers DTMF 1 (English) / 2 (Kannada)
    v1 = client.post("/twilio/voice", data={"CallSid": "CA_TEST_EN", "From": "+919000001002"})
    assert v1.status_code == 200
    assert "application/xml" in v1.headers["content-type"]
    assert "/twilio/language" in v1.text

    # Select Kannada (2)
    l_kn = client.post(
        "/twilio/language",
        data={"CallSid": "CA_TEST_KN", "Digits": "2", "From": "+919000001002"},
    )
    assert l_kn.status_code == 200
    assert 'language="kn-IN"' in l_kn.text

    # Ask about report without verifying yet -> asks for PIN/birth year
    p1 = client.post(
        "/twilio/process",
        data={"CallSid": "CA_TEST_KN", "SpeechResult": "ನನ್ನ ವರದಿ ಬಂದಿದೆಯೇ?", "From": "+919000001002"},
    )
    assert p1.status_code == 200
    assert "ಪಿನ್" in p1.text or "ವರ್ಷ" in p1.text

    # Verify with PIN 2233 -> answers from DB in Kannada
    p2 = client.post(
        "/twilio/process",
        data={"CallSid": "CA_TEST_KN", "SpeechResult": "2233", "From": "+919000001002"},
    )
    assert p2.status_code == 200
    assert "ಹೌದು ಅಮ್ಮಾ" in p2.text

    # Restart simulation: verify persisted DB & files survive new app instance
    diag_token = _login(client, "diag.asha", "TestDiagPass#2026", "diagnostic")
    client.post(
        "/api/diagnostic/reports/upload",
        headers={"Authorization": f"Bearer {diag_token}"},
        data={"patient_id": "DEVI-1004", "report_type": "Colposcopy Biopsy"},
        files={"file": ("persist.pdf", _minimal_pdf("PERSIST"), "application/pdf")},
    )

    import app.main as main_mod
    importlib.reload(main_mod)
    with TestClient(main_mod.app) as restarted_client:
        doc_token = _login(restarted_client, "dr.kavya", "TestDocPass#2026", "doctor")
        detail = restarted_client.get(
            "/api/doctor/patients/DEVI-1004",
            headers={"Authorization": f"Bearer {doc_token}"},
        )
        assert detail.status_code == 200
        assert detail.json()["referral_status"] == "Report available"
        assert detail.json()["report_count"] == 1
        rep_id = detail.json()["reports"][0]["id"]
        dl = restarted_client.get(
            f"/api/doctor/reports/{rep_id}/file",
            headers={"Authorization": f"Bearer {doc_token}"},
        )
        assert dl.status_code == 200
        assert b"PERSIST" in dl.content


def test_image_upload_doctor_filters_and_voice_reply_pipeline(
    client: TestClient, isolated_env, monkeypatch: pytest.MonkeyPatch
):
    diag_token = _login(client, "diag.asha", "TestDiagPass#2026", "diagnostic")
    doc_token = _login(client, "dr.kavya", "TestDocPass#2026", "doctor")
    diag_headers = {"Authorization": f"Bearer {diag_token}"}
    doc_headers = {"Authorization": f"Bearer {doc_token}"}

    # 1. PNG image upload by diagnostic staff
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    up_png = client.post(
        "/api/diagnostic/reports/upload",
        headers=diag_headers,
        data={"patient_id": "DEVI-1004", "report_type": "Colposcopy Image"},
        files={"file": ("colpo.png", png_bytes, "image/png")},
    )
    assert up_png.status_code == 201
    assert up_png.json()["report"]["content_type"] == "image/png"

    # 2. Doctor registers a new synthetic patient and filters dashboard
    reg_res = client.post(
        "/api/doctor/patients",
        headers=doc_headers,
        json={
            "patient_id": "DEVI-1099",
            "patient_name": "Anitha Demo",
            "phone_number": "9000001099",
            "birth_year": 1984,
            "verification_pin": "8899",
            "preferred_language": "en",
            "referring_hospital": "Hassan PHC (Demo)",
            "receiving_hospital": "State Referral Hospital (Demo)",
            "referral_date": "2026-12-01",
            "referral_status": "Referred",
        },
    )
    assert reg_res.status_code == 201

    dash = client.get("/api/doctor/dashboard?search=DEVI-1099", headers=doc_headers)
    assert dash.status_code == 200
    assert len(dash.json()["patients"]) == 1
    assert dash.json()["stats"]["total_patients"] >= 7

    # 3. Verify /voice and /voice-reply preserve headers and use DB-backed replies
    main_mod = isolated_env["main_mod"]
    monkeypatch.setattr(main_mod, "transcribe_audio", lambda *_args, **_kwargs: "DEVI-1002 2233")
    monkeypatch.setattr(
        main_mod,
        "generate_sarvam_audio",
        lambda _text, out_path, _lang: Path(out_path).write_bytes(b"RIFF....WAVEfmt "),
    )

    vr = client.post(
        "/voice-reply?session_id=voice-pipe-1&language=en",
        files={"audio": ("test.wav", b"RIFF0000WAVE", "audio/wav")},
    )
    assert vr.status_code == 200
    assert vr.headers.get("X-DEVI-Header-Encoding") == "uri-component"
    assert "DEVI-1002" in vr.headers.get("X-DEVI-Reply", "")
    assert vr.headers.get("X-DEVI-Language") == "en"

