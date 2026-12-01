"""Main FastAPI application for D.E.V.I. voice assistant and unified healthcare portal."""

from __future__ import annotations

import html
import logging
import os
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.config import (
    FRONTEND_DIR,
    PROJECT_ID_EN,
    PROJECT_ID_KN,
    SARVAM_API_KEY,
    SKIP_WHISPER_PRELOAD,
    TWILIO_AUDIO_DIR,
    is_dialogflow_configured,
    is_sarvam_configured,
)
from app.database import SessionLocal, check_database_health, get_db, init_db
from app.routers.auth_router import router as auth_router
from app.routers.diagnostic_router import router as diagnostic_router
from app.routers.doctor_router import router as doctor_router
from app.routers.voice_router import router as voice_router
from app.seed import seed_demo_data
from app.voice_service import get_or_create_call_session, process_conversational_turn

logger = logging.getLogger("devi.main")

_whisper_model = None
_whisper_load_attempted = False


def get_whisper_model():
    """Lazily load Faster-Whisper unless already loaded during startup."""
    global _whisper_model, _whisper_load_attempted
    if _whisper_model is not None:
        return _whisper_model
    if _whisper_load_attempted:
        return None
    _whisper_load_attempted = True
    try:
        from faster_whisper import WhisperModel

        print("Loading DEVI speech recognition...")
        _whisper_model = WhisperModel("small", device="cpu", compute_type="int8")
        print("DEVI speech recognition is ready!")
    except Exception as exc:
        logger.warning("Faster-Whisper could not be initialized (%s); English STT unavailable.", exc)
        _whisper_model = None
    return _whisper_model


if not SKIP_WHISPER_PRELOAD:
    get_whisper_model()

sarvam_client = None
if is_sarvam_configured():
    try:
        from sarvamai import SarvamAI

        print("Connecting to Sarvam...")
        sarvam_client = SarvamAI(api_subscription_key=SARVAM_API_KEY)
        print("DEVI's English and Kannada voices are ready!")
    except Exception as exc:
        logger.warning("Sarvam AI client initialization failed (%s); running without Sarvam.", exc)
else:
    logger.warning("SARVAM_API_KEY not configured; starting in demo mode without live Sarvam TTS/STT.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with SessionLocal() as db:
        seed_demo_data(db)
    yield


app = FastAPI(title="DEVI Multilingual Voice Assistant", lifespan=lifespan)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

app.include_router(auth_router)
app.include_router(diagnostic_router)
app.include_router(doctor_router)
app.include_router(voice_router)


class ChatRequest(BaseModel):
    message: str
    session_id: str = "devi-test-session"
    language: str = "en"
    caller_phone: str | None = None


class SpeakRequest(BaseModel):
    text: str
    language: str = "en"


def validate_language(language: str) -> str:
    language = language.lower().strip()
    if language not in ["en", "kn"]:
        raise HTTPException(
            status_code=400,
            detail="Language must be 'en' or 'kn'",
        )
    return language


def get_project_id(language: str) -> str:
    if language == "kn":
        return PROJECT_ID_KN
    return PROJECT_ID_EN


def send_to_dialogflow(
    message: str,
    session_id: str,
    language: str = "en",
) -> dict:
    """Detect intent using the existing English or Kannada Dialogflow ES agent."""
    language = validate_language(language)
    project_id = get_project_id(language)
    if not project_id:
        raise RuntimeError(f"Dialogflow project ID is not configured for '{language}'.")

    from google.cloud import dialogflow_v2 as dialogflow

    client = dialogflow.SessionsClient()
    session = client.session_path(project_id, session_id)

    text_input = dialogflow.TextInput(text=message, language_code=language)
    query_input = dialogflow.QueryInput(text=text_input)

    response = client.detect_intent(
        request={
            "session": session,
            "query_input": query_input,
        }
    )

    return {
        "devi_response": response.query_result.fulfillment_text,
        "intent": (
            response.query_result.intent.display_name
            if response.query_result.intent
            else None
        ),
    }


def generate_sarvam_audio(
    text: str,
    output_path: str,
    language: str = "en",
) -> None:
    """Synthesize speech with Sarvam Bulbul using the configured EN/KN voices."""
    language = validate_language(language)
    if sarvam_client is None:
        raise HTTPException(
            status_code=503,
            detail="Sarvam TTS is not configured in this demo environment (SARVAM_API_KEY missing).",
        )

    from sarvamai.play import save

    if language == "kn":
        language_code = "kn-IN"
        speaker = "chaitra_kn_conversation"
    else:
        language_code = "en-IN"
        speaker = "neha_en_customer"

    response = sarvam_client.text_to_speech.convert(
        text=text,
        language_code=language_code,
        model="bulbul:v4-flash",
        speaker=speaker,
        pace=1.0,
    )
    save(response, output_path)


AUDIO_MIME_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".flac": "audio/flac",
}


def remove_file_if_exists(path: str | None) -> None:
    if path and os.path.exists(path):
        os.remove(path)


def encode_header_value(value: str | None) -> str:
    """Percent-encode non-ASCII and control chars so Starlette Latin-1 headers never fail."""
    if not value:
        return ""
    return quote(value, safe=" .,!?'-")


def get_audio_suffix(filename: str | None) -> str:
    """Preserve a safe upload extension for Whisper/PyAV decoding."""
    _, ext = os.path.splitext(filename or "")
    ext = ext.lower()
    if ext in AUDIO_MIME_TYPES:
        return ext
    return ".mp3"


def transcribe_audio(audio_path: str, language: str, filename: str | None = None) -> str:
    """Transcribe English with Whisper and Kannada with Sarvam Saaras so Kannada stays in native script."""
    language = validate_language(language)

    if language == "kn":
        if sarvam_client is None:
            raise HTTPException(
                status_code=503,
                detail="Sarvam Kannada STT is not configured (SARVAM_API_KEY missing).",
            )
        suffix = get_audio_suffix(filename or audio_path)
        upload_name = filename or f"audio{suffix}"
        mime_type = AUDIO_MIME_TYPES.get(suffix, "audio/wav")
        with open(audio_path, "rb") as audio_file:
            response = sarvam_client.speech_to_text.transcribe(
                file=(upload_name, audio_file, mime_type),
                model="saaras:v4",
                mode="transcribe",
                language_code="kn-IN",
            )
        return (response.transcript or "").strip()

    model = get_whisper_model()
    if model is None:
        raise HTTPException(
            status_code=503,
            detail="Whisper speech recognition model is not available.",
        )
    segments, _ = model.transcribe(audio_path, language=language)
    return " ".join(segment.text.strip() for segment in segments).strip()


async def save_upload_to_temp_file(audio: UploadFile) -> str:
    """Read an uploaded audio file and persist it to a temporary file with a safe extension."""
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio file is empty")

    with tempfile.NamedTemporaryFile(
        delete=False,
        suffix=get_audio_suffix(audio.filename),
    ) as temp_file:
        temp_file.write(audio_bytes)
        return temp_file.name


@app.get("/")
def home():
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {
        "message": "Welcome to DEVI!",
        "status": "Backend is running",
        "languages": ["English", "Kannada"],
    }


@app.get("/portal")
def healthcare_portal():
    """Serve the unified D.E.V.I. Healthcare Portal for diagnostic staff and doctors."""
    portal_path = FRONTEND_DIR / "portal.html"
    if portal_path.exists():
        return FileResponse(str(portal_path))
    raise HTTPException(status_code=404, detail="Healthcare portal frontend not found")


@app.get("/api/info")
def api_info():
    return {
        "message": "Welcome to DEVI!",
        "status": "Backend is running",
        "languages": ["English", "Kannada"],
        "portal_url": "/portal",
    }


@app.get("/health")
def health():
    db_ok = check_database_health()
    df_en = is_dialogflow_configured("en")
    df_kn = is_dialogflow_configured("kn")
    sarvam_ok = is_sarvam_configured()
    demo_mode = not (df_en and df_kn and sarvam_ok)
    return {
        "status": "OK" if db_ok else "DEGRADED",
        "database": "connected" if db_ok else "unavailable",
        "demo_mode": demo_mode,
        "integrations": {
            "dialogflow_en": df_en,
            "dialogflow_kn": df_kn,
            "sarvam_ai": sarvam_ok,
            "whisper_loaded": _whisper_model is not None,
        },
    }


@app.post("/chat")
def chat(request: ChatRequest, db: Session = Depends(get_db)):
    try:
        language = validate_language(request.language)
        result = process_conversational_turn(
            db=db,
            message=request.message,
            session_id=request.session_id,
            language=language,
            caller_phone=request.caller_phone,
            dialogflow_fn=send_to_dialogflow,
        )
        return {
            "user_message": request.message,
            "language": language,
            **result,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/voice")
async def voice(
    audio: UploadFile = File(...),
    session_id: str = "devi-voice-session",
    language: str = "en",
    db: Session = Depends(get_db),
):
    temp_path = None
    try:
        language = validate_language(language)
        temp_path = await save_upload_to_temp_file(audio)
        transcript = transcribe_audio(temp_path, language, audio.filename)
        if not transcript:
            raise HTTPException(status_code=400, detail="No speech detected")

        result = process_conversational_turn(
            db=db,
            message=transcript,
            session_id=session_id,
            language=language,
            dialogflow_fn=send_to_dialogflow,
        )
        return {
            "transcript": transcript,
            "language": language,
            **result,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        remove_file_if_exists(temp_path)


@app.post("/speak")
def speak(request: SpeakRequest):
    temp_path = None
    try:
        language = validate_language(request.language)
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as temp_file:
            temp_path = temp_file.name

        generate_sarvam_audio(request.text, temp_path, language)
        return FileResponse(
            temp_path,
            media_type="audio/wav",
            filename="devi_response.wav",
            background=BackgroundTask(remove_file_if_exists, temp_path),
        )
    except HTTPException:
        remove_file_if_exists(temp_path)
        raise
    except Exception as e:
        remove_file_if_exists(temp_path)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/voice-reply")
async def voice_reply(
    audio: UploadFile = File(...),
    session_id: str = "devi-live-demo",
    language: str = "en",
    db: Session = Depends(get_db),
):
    input_path = None
    output_path = None
    try:
        language = validate_language(language)
        input_path = await save_upload_to_temp_file(audio)
        transcript = transcribe_audio(input_path, language, audio.filename)
        if not transcript:
            raise HTTPException(status_code=400, detail="No speech detected")

        result = process_conversational_turn(
            db=db,
            message=transcript,
            session_id=session_id,
            language=language,
            dialogflow_fn=send_to_dialogflow,
        )
        devi_text = result["devi_response"]
        if not devi_text:
            raise HTTPException(status_code=500, detail="DEVI did not generate a response")

        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as output_file:
            output_path = output_file.name

        generate_sarvam_audio(devi_text, output_path, language)
        remove_file_if_exists(input_path)
        input_path = None

        return FileResponse(
            output_path,
            media_type="audio/wav",
            filename="devi_reply.wav",
            headers={
                "X-DEVI-Transcript": encode_header_value(transcript),
                "X-DEVI-Reply": encode_header_value(devi_text),
                "X-DEVI-Intent": encode_header_value(result["intent"]),
                "X-DEVI-Language": language,
                "X-DEVI-Header-Encoding": "uri-component",
            },
            background=BackgroundTask(remove_file_if_exists, output_path),
        )
    except HTTPException:
        remove_file_if_exists(output_path)
        raise
    except Exception as e:
        remove_file_if_exists(output_path)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        remove_file_if_exists(input_path)


# ---------------- TWILIO PHONE INTEGRATION ----------------

TWILIO_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

# Keep in-memory cache synchronized with persistent CallSession records.
TWILIO_CALL_LANGUAGES: dict[str, str] = {}


def twilio_xml(content: str) -> Response:
    return Response(
        content=f'<?xml version="1.0" encoding="UTF-8"?><Response>{content}</Response>',
        media_type="application/xml",
    )


def twilio_base_url(request: Request) -> str:
    forwarded_host = request.headers.get("x-forwarded-host")
    host = forwarded_host or request.headers.get("host") or "localhost:8000"
    forwarded_proto = request.headers.get("x-forwarded-proto", "https")
    return f"{forwarded_proto}://{host}"


def create_twilio_audio(text: str, language: str = "en") -> str | None:
    """Create Sarvam audio when available; return None to fall back to Twilio <Say> if unconfigured."""
    if sarvam_client is None:
        return None
    filename = f"devi_{uuid.uuid4().hex}.wav"
    output_path = TWILIO_AUDIO_DIR / filename
    generate_sarvam_audio(text, str(output_path), language)
    if not output_path.exists():
        raise RuntimeError("Sarvam audio file was not created.")
    return filename


def _twilio_prompt_element(filename: str | None, fallback_text: str, base_url: str, language: str) -> str:
    if filename:
        audio_url = html.escape(f"{base_url}/twilio/audio/{filename}", quote=True)
        return f"<Play>{audio_url}</Play>"
    voice_lang = "kn-IN" if language == "kn" else "en-IN"
    return f'<Say language="{voice_lang}">{html.escape(fallback_text)}</Say>'


def twilio_play_and_listen(
    filename: str | None,
    base_url: str,
    language: str = "en",
    fallback_text: str = "",
) -> str:
    action_url = html.escape(f"{base_url}/twilio/process", quote=True)
    speech_language = "kn-IN" if language == "kn" else "en-IN"
    prompt_el = _twilio_prompt_element(filename, fallback_text, base_url, language)

    return (
        f'<Gather input="speech" action="{action_url}" '
        f'method="POST" language="{speech_language}" '
        'speechTimeout="auto" actionOnEmptyResult="true" timeout="8">'
        f"{prompt_el}"
        "</Gather>"
        '<Say voice="alice">I could not hear you. Please try again.</Say>'
        '<Redirect method="POST">/twilio/voice</Redirect>'
    )


@app.get("/twilio/audio/{filename}")
async def twilio_audio(filename: str):
    safe_name = Path(filename).name
    audio_path = TWILIO_AUDIO_DIR / safe_name
    if not audio_path.exists():
        return Response(status_code=404)
    return FileResponse(audio_path, media_type="audio/wav", filename=safe_name)


@app.post("/twilio/voice")
async def twilio_voice(request: Request, db: Session = Depends(get_db)):
    try:
        form = await request.form()
        call_sid = str(form.get("CallSid", "devi-phone-call"))
        caller_from = str(form.get("From", "")).strip() or None

        if caller_from:
            get_or_create_call_session(db, call_sid, caller_phone=caller_from)

        # Initial call: offer language selection.
        if call_sid not in TWILIO_CALL_LANGUAGES:
            greeting = (
                "Namaskara amma. Welcome to Devi. "
                "For English, press 1. "
                "Kannadadalli maatanaadalu, dayavittu 2 ottiri."
            )
            filename = create_twilio_audio(greeting, "en")
            base_url = twilio_base_url(request)
            action_url = html.escape(f"{base_url}/twilio/language", quote=True)
            prompt_el = _twilio_prompt_element(filename, greeting, base_url, "en")

            return twilio_xml(
                f'<Gather input="dtmf" numDigits="1" '
                f'action="{action_url}" method="POST" timeout="8">'
                f"{prompt_el}"
                "</Gather>"
                '<Say voice="alice">Please press 1 for English or 2 for Kannada.</Say>'
                '<Redirect method="POST">/twilio/voice</Redirect>'
            )

        language = TWILIO_CALL_LANGUAGES[call_sid]
        greeting = (
            "Namaskara amma. Naanu Devi. "
            "Nimma reports, hospital visits mattu treatment bagge "
            "sahaaya maadalu naanu illiddene. "
            "Nimage yaava sahaaya beku?"
            if language == "kn"
            else
            "Namaskara amma. I am Devi. "
            "I can help you with your reports, hospital visits, "
            "and questions about your treatment. "
            "Please tell me how I can help you today."
        )

        filename = create_twilio_audio(greeting, language)
        base_url = twilio_base_url(request)
        return twilio_xml(twilio_play_and_listen(filename, base_url, language, greeting))

    except Exception as e:
        logger.error("Twilio voice error: %s", type(e).__name__)
        return twilio_xml(
            '<Say voice="alice">Sorry amma, something went wrong. Please try again.</Say>'
            "<Hangup/>"
        )


@app.post("/twilio/language")
async def twilio_language(request: Request, db: Session = Depends(get_db)):
    try:
        form = await request.form()
        call_sid = str(form.get("CallSid", "devi-phone-call"))
        caller_from = str(form.get("From", "")).strip() or None
        digit = str(form.get("Digits", "")).strip()

        if digit == "2":
            language = "kn"
            greeting = (
                "Namaskara amma. Naanu Devi. "
                "Nimma reports, hospital visits mattu treatment bagge "
                "sahaaya maadalu naanu illiddene. "
                "Nimage yaava samasye ide?"
            )
        else:
            language = "en"
            greeting = (
                "Hello amma. I am Devi. "
                "I can help you with your reports, hospital visits, "
                "and treatment questions. How can I help you today?"
            )

        TWILIO_CALL_LANGUAGES[call_sid] = language
        get_or_create_call_session(db, call_sid, language=language, caller_phone=caller_from)

        filename = create_twilio_audio(greeting, language)
        base_url = twilio_base_url(request)
        return twilio_xml(twilio_play_and_listen(filename, base_url, language, greeting))

    except Exception as e:
        logger.error("Twilio language error: %s", type(e).__name__)
        return twilio_xml(
            '<Say voice="alice">Sorry amma, something went wrong.</Say><Hangup/>'
        )


@app.post("/twilio/process")
async def twilio_process(request: Request, db: Session = Depends(get_db)):
    try:
        form = await request.form()
        speech = str(form.get("SpeechResult", "")).strip()
        call_sid = str(form.get("CallSid", "devi-phone-call"))
        caller_from = str(form.get("From", "")).strip() or None

        session = get_or_create_call_session(db, call_sid, caller_phone=caller_from)
        language = TWILIO_CALL_LANGUAGES.get(call_sid, session.language or "en")

        if not speech:
            reply = (
                "Kshamisi amma, nimma maatu sariyagi kelisalilla. "
                "Dayavittu matte heli."
                if language == "kn"
                else
                "Sorry amma, I did not catch that. Could you please say it again?"
            )
        else:
            result = process_conversational_turn(
                db=db,
                message=speech,
                session_id=call_sid,
                language=language,
                caller_phone=caller_from,
                dialogflow_fn=send_to_dialogflow,
            )
            reply = result.get("devi_response") or (
                "Kshamisi amma, dayavittu matte heli."
                if language == "kn"
                else
                "Sorry amma, I could not understand that. Could you please try again?"
            )

        filename = create_twilio_audio(reply, language)
        base_url = twilio_base_url(request)
        return twilio_xml(twilio_play_and_listen(filename, base_url, language, reply))

    except Exception as e:
        logger.error("Twilio process error: %s", type(e).__name__)
        return twilio_xml(
            '<Say voice="alice">Sorry amma, something went wrong. Please try again.</Say>'
            "<Hangup/>"
        )
