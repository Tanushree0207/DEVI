"""Voice-to-database referral lookup, caller verification, and EN/KN response builder."""

from __future__ import annotations

import re
from typing import Callable

from sqlalchemy.orm import Session

from app.auth import verify_secret
from app.models import CallSession, Patient

MAX_VERIFICATION_ATTEMPTS = 3

PATIENT_ID_REGEX = re.compile(r"\b(?:DEVI[-_\s]?)?(\d{4})\b", re.IGNORECASE)
PHONE_REGEX = re.compile(r"(?:\+?91[\s-]?)?([6-9]\d{9})\b")
FOUR_DIGIT_CODE_REGEX = re.compile(r"\b(\d{4})\b")

FORGOT_ID_KEYWORDS = (
    "forgot",
    "don't remember",
    "do not remember",
    "lost my id",
    "no patient id",
    "forgot id",
    "forgot my id",
    "ಮರೆತಿದ್ದೇನೆ",
    "ಐಡಿ ಗೊತ್ತಿಲ್ಲ",
    "ಐಡಿ ಮರೆತಿದ್ದೇನೆ",
    "ನೆನಪಿಲ್ಲ",
)

REPORT_KEYWORDS = (
    "report",
    "reports",
    "result",
    "results",
    "test",
    "lab",
    "cytology",
    "biopsy",
    "arrived",
    "ready",
    "uploaded",
    "ವರದಿ",
    "ರಿಪೋರ್ಟ್",
    "ಪರೀಕ್ಷೆ",
    "ಬಂದಿದೆಯೇ",
    "ಬಂದಿದೆಯಾ",
)

APPOINTMENT_KEYWORDS = (
    "appointment",
    "visit",
    "date",
    "schedule",
    "when should i come",
    "when is my",
    "ಅಪಾಯಿಂಟ್",
    "ಭೇಟಿ",
    "ದಿನಾಂಕ",
    "ಯಾವಾಗ",
)

REFERRAL_KEYWORDS = (
    "referral",
    "referred",
    "hospital",
    "status",
    "next step",
    "follow up",
    "follow-up",
    "arrived at hospital",
    "checked in",
    "ಆಸ್ಪತ್ರೆ",
    "ರೆಫರಲ್",
    "ಸ್ಥಿತಿ",
    "ಮುಂದಿನ ಹಂತ",
)

SUMMARY_KEYWORDS = (
    "my details",
    "my record",
    "my status",
    "check my",
    "patient id",
    "ನನ್ನ ವಿವರ",
    "ನನ್ನ ಸ್ಥಿತಿ",
)


def normalize_phone_digits(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return f"+{digits}" if digits else ""


def get_or_create_call_session(
    db: Session,
    session_id: str,
    language: str | None = None,
    caller_phone: str | None = None,
) -> CallSession:
    """Fetch or create persistent voice/call session state in the shared database."""
    session = db.query(CallSession).filter(CallSession.session_id == session_id).first()
    if not session:
        session = CallSession(
            session_id=session_id,
            language=language if language in ("en", "kn") else "en",
            caller_phone=normalize_phone_digits(caller_phone) if caller_phone else "",
        )
        db.add(session)
        db.commit()
        db.refresh(session)
    else:
        changed = False
        if language in ("en", "kn") and session.language != language:
            session.language = language
            changed = True
        if caller_phone:
            norm = normalize_phone_digits(caller_phone)
            if norm and session.caller_phone != norm:
                session.caller_phone = norm
                changed = True
        if changed:
            db.commit()
            db.refresh(session)
    return session


def _extract_patient_id(text: str) -> str | None:
    # Accept IDs transcribed as digits or separated by hyphens/spaces.
    compact_digits = re.sub(r"(?<!\d)(\d)[\s-]+(\d)[\s-]+(\d)[\s-]+(\d)(?!\d)", r"\1\2\3\4", text or "")
    match = PATIENT_ID_REGEX.search(compact_digits)
    if match:
        return match.group(1)

    # Accept transcripts such as "one zero zero one".
    words = re.findall(r"[a-z]+", (text or "").lower())
    digit_words = {
        "zero": "0", "oh": "0", "o": "0",
        "one": "1", "two": "2", "three": "3",
        "four": "4", "five": "5", "six": "6",
        "seven": "7", "eight": "8", "nine": "9",
    }

    for index in range(len(words) - 3):
        group = words[index:index + 4]
        if all(word in digit_words for word in group):
            return "".join(digit_words[word] for word in group)

    # Accept transcripts such as "one thousand and one".
    number_words = {
        "zero": 0, "one": 1, "two": 2, "three": 3,
        "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9,
    }

    for index in range(len(words) - 2):
        group = words[index:index + 5]
        if group and group[0] in number_words:
            if "thousand" in group and number_words[group[0]] == 1:
                remainder = [
                    word for word in group[group.index("thousand") + 1:]
                    if word != "and"
                ]
                if len(remainder) == 1 and remainder[0] in number_words:
                    return f"100{number_words[remainder[0]]}"

    return None


def _extract_phone(text: str) -> str | None:
    compact = re.sub(r"[\s-]+", "", text)
    match = PHONE_REGEX.search(compact)
    if match:
        return f"+91{match.group(1)}"
    return None


def _extract_verification_codes(text: str) -> list[str]:
    text = text or ""
    codes = set(FOUR_DIGIT_CODE_REGEX.findall(text))

    # Handle separated numeric digits: 1-1-2-2 or 1 1 2 2
    compact = re.sub(
        r"(?<!\d)(\d)[\s,.-]+(\d)[\s,.-]+(\d)[\s,.-]+(\d)(?!\d)",
        r"\1\2\3\4",
        text,
    )
    codes.update(FOUR_DIGIT_CODE_REGEX.findall(compact))

    digit_words = {
        # English
        "zero": "0", "oh": "0", "one": "1", "two": "2",
        "three": "3", "four": "4", "five": "5", "six": "6",
        "seven": "7", "eight": "8", "nine": "9",

        # Kannada script
        "ಸೊನ್ನೆ": "0", "ಶೂನ್ಯ": "0", "ಒಂದು": "1",
        "ಎರಡು": "2", "ಮೂರು": "3", "ನಾಲ್ಕು": "4",
        "ಐದು": "5", "ಆರು": "6", "ಏಳು": "7",
        "ಎಂಟು": "8", "ಒಂಬತ್ತು": "9",

        # Kannada transliteration
        "sonne": "0", "shoonya": "0", "ondu": "1",
        "eradu": "2", "mooru": "3", "naalku": "4",
        "nalku": "4", "aidu": "5", "aivu": "5",
        "aaru": "6", "elu": "7", "eelu": "7",
        "entu": "8", "ombattu": "9",
    }

    tokens = re.findall(r"[a-z]+|[\u0C80-\u0CFF]+|\d+", text.lower())

    for i in range(len(tokens) - 3):
        group = tokens[i:i + 4]
        if all(token in digit_words for token in group):
            codes.add("".join(digit_words[token] for token in group))

    return sorted(codes)
def _detect_personal_intent(text: str) -> str | None:
    lowered = text.lower()
    if any(k in lowered for k in FORGOT_ID_KEYWORDS):
        return "forgot_id"
    if any(k in lowered for k in REPORT_KEYWORDS):
        return "report"
    if any(k in lowered for k in APPOINTMENT_KEYWORDS):
        return "appointment"
    if any(k in lowered for k in REFERRAL_KEYWORDS):
        return "referral"
    if any(k in lowered for k in SUMMARY_KEYWORDS):
        return "summary"
    return None


def _verify_patient_code(patient: Patient, code: str) -> bool:
    code = code.strip()
    if verify_secret(code, patient.verification_pin_hash):
        return True
    if code.isdigit() and int(code) == patient.birth_year:
        return True
    return False


def _format_date(d) -> str:
    if not d:
        return ""
    return d.strftime("%d %B %Y")


def build_authorised_response(patient: Patient, intent: str, language: str) -> str:
    """Build a strictly factual English or Kannada response from the shared database record."""
    reports = patient.reports
    latest_report = reports[0] if reports else None
    receiving = patient.receiving_hospital or "your receiving referral hospital"
    diag_centre = patient.diagnostic_centre or "your diagnostic centre"
    appt_str = _format_date(patient.appointment_date)

    if intent == "report":
        if latest_report:
            uploaded_str = _format_date(latest_report.uploaded_at)
            contact_note = (
                f" ({patient.receiving_hospital_contact})"
                if patient.receiving_hospital_contact
                else ""
            )
            if language == "kn":
                return (
                    f"ಹೌದು ಅಮ್ಮಾ, ನಿಮ್ಮ {latest_report.report_type} ವರದಿ {uploaded_str} ರಂದು ಅಪ್‌ಲೋಡ್ ಆಗಿದೆ. "
                    f"ಮುಂದಿನ ಹಂತಗಳಿಗಾಗಿ ದಯವಿಟ್ಟು {receiving}{contact_note} ಅನ್ನು ಸಂಪರ್ಕಿಸಿ."
                )
            return (
                f"Yes amma, your {latest_report.report_type} report has been uploaded on {uploaded_str}. "
                f"Please contact {receiving}{contact_note} for the next steps."
            )
        if language == "kn":
            return (
                f"ಇನ್ನೂ ಇಲ್ಲ ಅಮ್ಮಾ. ನಿಮ್ಮ ವರದಿ ಇನ್ನೂ ವ್ಯವಸ್ಥೆಯಲ್ಲಿ ಅಪ್‌ಲೋಡ್ ಆಗಿಲ್ಲ. "
                f"ದಯವಿಟ್ಟು {diag_centre} ನೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ."
            )
        return (
            f"Not yet amma. Your report has not been uploaded to the system yet. "
            f"Please check with {diag_centre}."
        )

    if intent == "appointment":
        if patient.patient_arrived or patient.referral_status == "Patient arrived":
            if language == "kn":
                return (
                    f"ನಿಮ್ಮ ದಾಖಲೆಗಳ ಪ್ರಕಾರ ನೀವು ಈಗಾಗಲೇ {receiving} ಗೆ ಭೇಟಿ ನೀಡಿದ್ದೀರಿ. "
                    f"ಪ್ರಸ್ತುತ ರೆಫರಲ್ ಸ್ಥಿತಿ: {patient.referral_status}."
                )
            return (
                f"Your record confirms you have arrived at {receiving}. "
                f"Your current referral status is {patient.referral_status}."
            )
        if appt_str:
            if language == "kn":
                return (
                    f"ಅಮ್ಮಾ, ನಿಮ್ಮ ಮುಂದಿನ ಭೇಟಿ {appt_str} ರಂದು {receiving} ನಲ್ಲಿ ನಿಗದಿಯಾಗಿದೆ. "
                    f"ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ: {patient.referral_status}. ದಯವಿಟ್ಟು ಸಮಯಕ್ಕೆ ಸರಿಯಾಗಿ ಭೇಟಿ ನೀಡಿ."
                )
            return (
                f"Amma, your appointment at {receiving} is scheduled for {appt_str}. "
                f"Your current referral status is {patient.referral_status}. Please bring your referral slip and any available reports."
            )
        if language == "kn":
            return (
                f"ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ದಿನಾಂಕ ಇನ್ನೂ ನಿಗದಿಯಾಗಿಲ್ಲ ಅಮ್ಮಾ. "
                f"ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ: {patient.referral_status}. "
                f"ಮುಂದಿನ ಮಾರ್ಗದರ್ಶನಕ್ಕಾಗಿ {receiving} ಅನ್ನು ಸಂಪರ್ಕಿಸಿ."
            )
        return (
            f"Your appointment date has not been scheduled yet, amma. "
            f"Your current referral status is {patient.referral_status}. "
            f"Please contact {receiving} for scheduling assistance."
        )

    if intent == "referral":
        status_guidance_en = {
            "Referred": f"Please complete your diagnostic test at {diag_centre}.",
            "Awaiting diagnostic report": f"Your sample is pending upload from {diag_centre}.",
            "Report available": f"Your report is available in the system. Please contact {receiving} to confirm your appointment.",
            "Appointment scheduled": (
                f"Your visit is scheduled for {appt_str} at {receiving}."
                if appt_str
                else f"Please confirm your visit time with {receiving}."
            ),
            "Patient arrived": f"Your arrival at {receiving} is recorded in our system.",
            "Follow-up required": f"A follow-up visit is marked as required. Please contact {receiving} or your health coordinator.",
        }
        status_guidance_kn = {
            "Referred": f"ದಯವಿಟ್ಟು {diag_centre} ನಲ್ಲಿ ನಿಮ್ಮ ಪರೀಕ್ಷೆಯನ್ನು ಪೂರ್ಣಗೊಳಿಸಿ.",
            "Awaiting diagnostic report": f"ನಿಮ್ಮ ವರದಿ {diag_centre} ನಿಂದ ಇನ್ನೂ ಅಪ್‌ಲೋಡ್ ಆಗಬೇಕಿದೆ.",
            "Report available": f"ನಿಮ್ಮ ವರದಿ ಲಭ್ಯವಿದೆ. ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್‌ಗಾಗಿ ದಯವಿಟ್ಟು {receiving} ಅನ್ನು ಸಂಪರ್ಕಿಸಿ.",
            "Appointment scheduled": (
                f"ನಿಮ್ಮ ಭೇಟಿ {appt_str} ರಂದು {receiving} ನಲ್ಲಿ ನಿಗದಿಯಾಗಿದೆ."
                if appt_str
                else f"ದಯವಿಟ್ಟು {receiving} ನೊಂದಿಗೆ ಭೇಟಿ ಸಮಯವನ್ನು ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ."
            ),
            "Patient arrived": f"{receiving} ನಲ್ಲಿ ನಿಮ್ಮ ಆಗಮನ ದಾಖಲಾಗಿದೆ.",
            "Follow-up required": f"ನಿಮಗೆ ಫಾಲೋ-ಅಪ್ ಭೇಟಿ ಅಗತ್ಯವಿದೆ. ದಯವಿಟ್ಟು {receiving} ಅಥವಾ ಆರೋಗ್ಯ ಸಂಯೋಜಕರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        }

        if language == "kn":
            next_step = status_guidance_kn.get(patient.referral_status, "")
            return (
                f"ಅಮ್ಮಾ, ನಿಮ್ಮನ್ನು {patient.referring_hospital} ನಿಂದ {receiving} ಗೆ ರೆಫರ್ ಮಾಡಲಾಗಿದೆ. "
                f"ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ: {patient.referral_status}. {next_step}"
            ).strip()

        next_step = status_guidance_en.get(patient.referral_status, "")
        return (
            f"Amma, you were referred from {patient.referring_hospital} to {receiving}. "
            f"Your current referral status is {patient.referral_status}. {next_step}"
        ).strip()

    # Summary / forgot_id recovery once verified
    report_line_en = (
        f"Your latest {latest_report.report_type} report has been uploaded."
        if latest_report
        else "Your diagnostic report has not been uploaded yet."
    )
    report_line_kn = (
        f"ನಿಮ್ಮ ಇತ್ತೀಚಿನ {latest_report.report_type} ವರದಿ ಅಪ್‌ಲೋಡ್ ಆಗಿದೆ."
        if latest_report
        else "ನಿಮ್ಮ ವರದಿ ಇನ್ನೂ ಅಪ್‌ಲೋಡ್ ಆಗಿಲ್ಲ."
    )
    if language == "kn":
        appt_note = f" ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ದಿನಾಂಕ: {appt_str}." if appt_str else ""
        return (
            f"ನಿಮ್ಮ ರೋಗಿ ಐಡಿ {patient.patient_id} ಆಗಿದೆ. ರೆಫರಲ್ ಆಸ್ಪತ್ರೆ: {receiving}. "
            f"ಸ್ಥಿತಿ: {patient.referral_status}.{appt_note} {report_line_kn}"
        )
    appt_note = f" Appointment date: {appt_str}." if appt_str else ""
    return (
        f"Your Patient ID is {patient.patient_id}. Receiving hospital: {receiving}. "
        f"Referral status: {patient.referral_status}.{appt_note} {report_line_en}"
    )


def _general_guidance_fallback(language: str) -> str:
    if language == "kn":
        return (
            "ನಮಸ್ಕಾರ ಅಮ್ಮಾ, ನಾನು ದೇವಿ. ವರದಿ, ರೆಫರಲ್ ಅಥವಾ ಆಸ್ಪತ್ರೆ ಭೇಟಿಯ ಬಗ್ಗೆ ಸಾಮಾನ್ಯ ಮಾರ್ಗದರ್ಶನಕ್ಕೆ "
            "ನಾನು ಸಹಾಯ ಮಾಡಬಲ್ಲೆ. ನಿಮ್ಮ ವೈಯಕ್ತಿಕ ವರದಿ ಸ್ಥಿತಿಯನ್ನು ತಿಳಿಯಲು ನಿಮ್ಮ ರೋಗಿ ಐಡಿ ಮತ್ತು ಪಿನ್ ತಿಳಿಸಿ."
        )
    return (
        "Namaskara amma, I am DEVI. I can share general guidance about cervical screening referrals, "
        "diagnostic tests, and hospital visits. To check your personal report or appointment status, "
        "please share your Patient ID and 4-digit verification PIN."
    )


def process_conversational_turn(
    db: Session,
    message: str,
    session_id: str,
    language: str = "en",
    caller_phone: str | None = None,
    dialogflow_fn: Callable[[str, str, str], dict] | None = None,
) -> dict:
    """Route a patient utterance through DB-backed verification/lookup or Dialogflow guidance."""
    text = (message or "").strip()
    session = get_or_create_call_session(db, session_id, language=language, caller_phone=caller_phone)
    lang = session.language

    # A four-digit number is an ID only when DEVI has asked for the Patient ID.
    # This prevents a spoken PIN from being mistaken for a patient ID.
    extracted_pid = (
        _extract_patient_id(text)
        if session.awaiting_field == "patient_id"
        else None
    )
    extracted_phone = _extract_phone(text)
    extracted_codes = _extract_verification_codes(text)
    detected_intent = _detect_personal_intent(text)

    # Check if the caller is providing a Patient ID or Phone Number to identify themselves
    if extracted_pid:
        patient = db.query(Patient).filter(Patient.patient_id == extracted_pid).first()
        session.candidate_patient_id = extracted_pid if patient else None
        session.verified = False
        session.failed_attempts = 0
        session.awaiting_field = "verification_code" if patient else "patient_id"
        if detected_intent and detected_intent != "forgot_id":
            session.pending_intent = detected_intent
        db.commit()

        if not patient:
            reply = (
                f"ಕ್ಷಮಿಸಿ ಅಮ್ಮಾ, {extracted_pid} ಐಡಿ ದಾಖಲೆಯಲ್ಲಿ ಕಂಡುಬಂದಿಲ್ಲ. "
                "ದಯವಿಟ್ಟು ನಿಮ್ಮ ಸರಿಯಾದ ರೋಗಿ ಐಡಿ ಅಥವಾ ನೋಂದಾಯಿತ ಮೊಬೈಲ್ ಸಂಖ್ಯೆಯನ್ನು ಹೇಳಿ."
                if lang == "kn"
                else f"Sorry amma, I could not find {extracted_pid}. Please share your registered phone number or double-check your Patient ID."
            )
            return {
                "devi_response": reply,
                "intent": "patient.lookup.not_found",
                "verified": False,
            }

        # Check if they also spoke their PIN/birth year in the same sentence
        for code in extracted_codes:
            if _verify_patient_code(patient, code):
                session.verified = True
                session.awaiting_field = None
                intent_to_answer = session.pending_intent or "summary"
                session.pending_intent = None
                db.commit()
                return {
                    "devi_response": build_authorised_response(patient, intent_to_answer, lang),
                    "intent": f"db.{intent_to_answer}",
                    "verified": True,
                }

        reply = (
            f"ಧನ್ಯವಾದಗಳು ಅಮ್ಮಾ. ನಿಮ್ಮ ಗೌಪ್ಯತೆಗಾಗಿ, ದಯವಿಟ್ಟು ನಿಮ್ಮ 4 ಅಂಕಿಯ ಪಿನ್ ಅಥವಾ ಹುಟ್ಟಿದ ವರ್ಷವನ್ನು ತಿಳಿಸಿ."
            if lang == "kn"
            else "Thank you amma. For your privacy, please say your 4-digit verification PIN or birth year before I share your details."
        )
        return {
            "devi_response": reply,
            "intent": "patient.verification.requested",
            "verified": False,
        }

    # Forgotten Patient ID flow
    if detected_intent == "forgot_id":
        session.pending_intent = "summary"
        if session.caller_phone and not extracted_phone:
            candidate = db.query(Patient).filter(Patient.phone_number == session.caller_phone).first()
            if candidate:
                session.candidate_patient_id = candidate.patient_id
                session.awaiting_field = "verification_code"
                db.commit()
                reply = (
                    "ಚಿಂತಿಸಬೇಡಿ ಅಮ್ಮಾ. ನಿಮ್ಮ ನೋಂದಾಯಿತ ಫೋನ್ ಸಂಖ್ಯೆ ಕಂಡುಬಂದಿದೆ. "
                    "ನಿಮ್ಮ ಗುರುತನ್ನು ಖಚಿತಪಡಿಸಲು ದಯವಿಟ್ಟು ನಿಮ್ಮ 4 ಅಂಕಿಯ ಪಿನ್ ಅಥವಾ ಹುಟ್ಟಿದ ವರ್ಷವನ್ನು ತಿಳಿಸಿ."
                    if lang == "kn"
                    else "Do not worry amma. I see your registered phone number. To confirm your identity and retrieve your Patient ID, please tell me your 4-digit verification PIN or birth year."
                )
                return {
                    "devi_response": reply,
                    "intent": "patient.recovery.verify",
                    "verified": False,
                }

        session.awaiting_field = "phone_number"
        db.commit()
        reply = (
            "ಚಿಂತಿಸಬೇಡಿ ಅಮ್ಮಾ. ನಿಮ್ಮ ರೋಗಿ ಐಡಿ ಮರೆತಿದ್ದರೆ, ದಯವಿಟ್ಟು ನಿಮ್ಮ ನೋಂದಾಯಿತ 10 ಅಂಕಿಯ ಮೊಬೈಲ್ ಸಂಖ್ಯೆಯನ್ನು ಹೇಳಿ."
            if lang == "kn"
            else "Do not worry amma. If you forgot your Patient ID, please tell me your registered 10-digit mobile number."
        )
        return {
            "devi_response": reply,
            "intent": "patient.recovery.ask_phone",
            "verified": False,
        }

    # Phone number spoken for lookup/recovery
    if extracted_phone and not session.verified:
        patient = db.query(Patient).filter(Patient.phone_number == extracted_phone).first()
        if not patient:
            session.awaiting_field = "phone_number"
            db.commit()
            reply = (
                "ಕ್ಷಮಿಸಿ ಅಮ್ಮಾ, ಆ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ನಮ್ಮ ದಾಖಲೆಯಲ್ಲಿ ಕಂಡುಬಂದಿಲ್ಲ. ಸಾಮಾನ್ಯ ಮಾಹಿತಿಗಾಗಿ ನಿಮ್ಮ ಪ್ರಶ್ನೆಯನ್ನು ಕೇಳಬಹುದು."
                if lang == "kn"
                else "Sorry amma, that phone number is not registered in our system. You can still ask general questions, or check with your referring hospital."
            )
            return {
                "devi_response": reply,
                "intent": "patient.phone.not_found",
                "verified": False,
            }

        session.candidate_patient_id = patient.patient_id
        session.awaiting_field = "verification_code"
        db.commit()
        for code in extracted_codes:
            if _verify_patient_code(patient, code):
                session.verified = True
                session.awaiting_field = None
                intent_to_answer = session.pending_intent or "summary"
                session.pending_intent = None
                db.commit()
                return {
                    "devi_response": build_authorised_response(patient, intent_to_answer, lang),
                    "intent": f"db.{intent_to_answer}",
                    "verified": True,
                }

        reply = (
            "ಧನ್ಯವಾದಗಳು ಅಮ್ಮಾ. ನಿಮ್ಮ ಗುರುತನ್ನು ಖಚಿತಪಡಿಸಲು ನಿಮ್ಮ 4 ಅಂಕಿಯ ಪಿನ್ ಅಥವಾ ಹುಟ್ಟಿದ ವರ್ಷವನ್ನು ತಿಳಿಸಿ."
            if lang == "kn"
            else "Thank you amma. To protect your privacy, please share your 4-digit verification PIN or birth year."
        )
        return {
            "devi_response": reply,
            "intent": "patient.verification.requested",
            "verified": False,
        }

    # Verification attempt when awaiting PIN/birth year
    if session.candidate_patient_id and not session.verified and extracted_codes:
        if session.failed_attempts >= MAX_VERIFICATION_ATTEMPTS:
            reply = (
                "ನಿಮ್ಮ ಗೌಪ್ಯತೆಗಾಗಿ, ಹಲವು ವಿಫಲ ಪ್ರಯತ್ನಗಳ ನಂತರ ವೈಯಕ್ತಿಕ ದಾಖಲೆಗಳನ್ನು ತೆರೆಯಲಾಗುವುದಿಲ್ಲ. "
                "ದಯವಿಟ್ಟು ನಿಮ್ಮ ರೆಫರಲ್ ಆಸ್ಪತ್ರೆಯನ್ನು ನೇರವಾಗಿ ಸಂಪರ್ಕಿಸಿ."
                if lang == "kn"
                else "For your privacy, I cannot disclose personal records after multiple unsuccessful verification attempts. Please contact your referring hospital directly for assistance."
            )
            return {
                "devi_response": reply,
                "intent": "patient.verification.locked",
                "verified": False,
            }

        patient = db.query(Patient).filter(Patient.patient_id == session.candidate_patient_id).first()
        if patient and any(_verify_patient_code(patient, code) for code in extracted_codes):
            session.verified = True
            session.awaiting_field = None
            intent_to_answer = session.pending_intent or detected_intent or "summary"
            session.pending_intent = None
            db.commit()
            return {
                "devi_response": build_authorised_response(patient, intent_to_answer, lang),
                "intent": f"db.{intent_to_answer}",
                "verified": True,
            }

        session.failed_attempts += 1
        db.commit()
        if session.failed_attempts >= MAX_VERIFICATION_ATTEMPTS:
            reply = (
                "ಪರಿಶೀಲನೆ ಪೂರ್ಣಗೊಳಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ ಅಮ್ಮಾ. ಗೌಪ್ಯತೆಗಾಗಿ ವೈಯಕ್ತಿಕ ವಿವರಗಳನ್ನು ಹಂಚಿಕೊಳ್ಳಲು ಸಾಧ್ಯವಿಲ್ಲ. "
                "ದಯವಿಟ್ಟು ನಿಮ್ಮ ಆಸ್ಪತ್ರೆ ಅಥವಾ ಡಯಾಗ್ನೋಸ್ಟಿಕ್ ಕೇಂದ್ರವನ್ನು ಸಂಪರ್ಕಿಸಿ."
                if lang == "kn"
                else "Verification could not be completed, amma. For your privacy, I can only provide general guidance. Please contact your hospital or diagnostic centre directly."
            )
        else:
            reply = (
                "ಕ್ಷಮಿಸಿ ಅಮ್ಮಾ, ಆ ಪಿನ್ ಅಥವಾ ಹುಟ್ಟಿದ ವರ್ಷ ಹೊಂದಿಕೆಯಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೊಮ್ಮೆ ಪ್ರಯತ್ನಿಸಿ."
                if lang == "kn"
                else "Sorry amma, that verification PIN or birth year did not match. Please try again."
            )
        return {
            "devi_response": reply,
            "intent": "patient.verification.failed",
            "verified": False,
        }

    # Personal query (report, appointment, referral, summary)
    if detected_intent in ("report", "appointment", "referral", "summary"):
        if session.verified and session.candidate_patient_id:
            patient = db.query(Patient).filter(Patient.patient_id == session.candidate_patient_id).first()
            if patient:
                return {
                    "devi_response": build_authorised_response(patient, detected_intent, lang),
                    "intent": f"db.{detected_intent}",
                    "verified": True,
                }

        # Not yet verified! Look up caller_phone if available without revealing sensitive info
        session.pending_intent = detected_intent
        if not session.candidate_patient_id and session.caller_phone:
            caller_patient = db.query(Patient).filter(Patient.phone_number == session.caller_phone).first()
            if caller_patient:
                session.candidate_patient_id = caller_patient.patient_id

        if session.candidate_patient_id:
            session.awaiting_field = "verification_code"
            db.commit()
            reply = (
                "ನಿಮ್ಮ ವೈಯಕ್ತಿಕ ವರದಿ ಅಥವಾ ರೆಫರಲ್ ವಿವರಗಳನ್ನು ಹಂಚಿಕೊಳ್ಳುವ ಮೊದಲು, "
                "ದಯವಿಟ್ಟು ನಿಮ್ಮ 4 ಅಂಕಿಯ ಪಿನ್ ಅಥವಾ ಹುಟ್ಟಿದ ವರ್ಷವನ್ನು ತಿಳಿಸಿ."
                if lang == "kn"
                else "Before I check your personal record, please tell me your 4-digit verification PIN or birth year."
            )
            return {
                "devi_response": reply,
                "intent": "patient.verification.requested",
                "verified": False,
            }

        session.awaiting_field = "patient_id"
        db.commit()
        reply = (
            "ನಿಮ್ಮ ವರದಿ ಅಥವಾ ರೆಫರಲ್ ವಿವರಗಳನ್ನು ಪರಿಶೀಲಿಸಲು, ದಯವಿಟ್ಟು ನಿಮ್ಮ ರೋಗಿ ಐಡಿ "
            "(ಉದಾಹರಣೆಗೆ 1001) ಅಥವಾ ನೋಂದಾಯಿತ ಮೊಬೈಲ್ ಸಂಖ್ಯೆಯನ್ನು ತಿಳಿಸಿ."
            if lang == "kn"
            else "To check your personal report or referral status, please share your Patient ID such as 1001, or tell me your registered mobile number."
        )
        return {
            "devi_response": reply,
            "intent": "patient.identification.requested",
            "verified": False,
        }

    # General non-personal conversation -> delegate to existing Dialogflow integration
    if dialogflow_fn is not None:
        try:
            df_result = dialogflow_fn(text, session_id, lang)
            df_reply = df_result.get("devi_response") or _general_guidance_fallback(lang)
            df_intent = str(df_result.get("intent") or "").lower()

            # Remember that DEVI is waiting for the Patient ID after its welcome prompt.
            if "welcome" in df_intent or (
                "patient id" in df_reply.lower()
                and any(word in df_reply.lower() for word in ("know", "share", "tell"))
            ):
                session.awaiting_field = "patient_id"
                db.commit()

            return {
                "devi_response": df_reply,
                "intent": df_result.get("intent"),
                "verified": session.verified,
            }
        except Exception:
            return {
                "devi_response": _general_guidance_fallback(lang),
                "intent": "general.guidance.fallback",
                "verified": session.verified,
            }

    return {
        "devi_response": _general_guidance_fallback(lang),
        "intent": "general.guidance.fallback",
        "verified": session.verified,
    }
