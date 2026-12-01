
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile, File, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from pydantic import BaseModel

from faster_whisper import WhisperModel
from google.cloud import dialogflow_v2 as dialogflow
from sarvamai import SarvamAI
from sarvamai.play import save

load_dotenv()

PROJECT_ID_EN = os.getenv("GOOGLE_CLOUD_PROJECT")
PROJECT_ID_KN = os.getenv("GOOGLE_CLOUD_PROJECT_KN")
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")

if not PROJECT_ID_EN:
    raise RuntimeError("GOOGLE_CLOUD_PROJECT is missing from .env")

if not PROJECT_ID_KN:
    raise RuntimeError("GOOGLE_CLOUD_PROJECT_KN is missing from .env")

if not SARVAM_API_KEY:
    raise RuntimeError("SARVAM_API_KEY is missing from .env")

app = FastAPI(title="DEVI Multilingual Voice Assistant")

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

print("Loading DEVI speech recognition...")
whisper_model = WhisperModel(
    "small",
    device="cpu",
    compute_type="int8"
)
print("DEVI speech recognition is ready!")

print("Connecting to Sarvam...")
sarvam_client = SarvamAI(
    api_subscription_key=SARVAM_API_KEY
)
print("DEVI's English and Kannada voices are ready!")


class ChatRequest(BaseModel):
    message: str
    session_id: str = "devi-test-session"
    language: str = "en"


class SpeakRequest(BaseModel):
    text: str
    language: str = "en"


def validate_language(language: str):
    language = language.lower().strip()

    if language not in ["en", "kn"]:
        raise HTTPException(
            status_code=400,
            detail="Language must be 'en' or 'kn'"
        )

    return language


def get_project_id(language: str):
    if language == "kn":
        return PROJECT_ID_KN

    return PROJECT_ID_EN


def send_to_dialogflow(
    message: str,
    session_id: str,
    language: str = "en"
):
    language = validate_language(language)

    project_id = get_project_id(language)

    client = dialogflow.SessionsClient()
    session = client.session_path(project_id, session_id)

    text_input = dialogflow.TextInput(
        text=message,
        language_code=language
    )

    query_input = dialogflow.QueryInput(text=text_input)

    response = client.detect_intent(
        request={
            "session": session,
            "query_input": query_input
        }
    )

    return {
        "devi_response": response.query_result.fulfillment_text,
        "intent": (
            response.query_result.intent.display_name
            if response.query_result.intent else None
        )
    }


def generate_sarvam_audio(
    text: str,
    output_path: str,
    language: str = "en"
):
    language = validate_language(language)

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
        pace=1.0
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

    segments, _ = whisper_model.transcribe(
        audio_path,
        language=language,
    )
    return " ".join(segment.text.strip() for segment in segments).strip()


async def save_upload_to_temp_file(audio: UploadFile) -> str:
    """Read an uploaded audio file and persist it to a temporary file with a safe extension."""
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(
            status_code=400,
            detail="Audio file is empty",
        )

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
        "languages": ["English", "Kannada"]
    }


@app.get("/api/info")
def api_info():
    return {
        "message": "Welcome to DEVI!",
        "status": "Backend is running",
        "languages": ["English", "Kannada"]
    }


@app.get("/health")
def health():
    return {"status": "OK"}


@app.post("/chat")
def chat(request: ChatRequest):
    try:
        language = validate_language(request.language)

        result = send_to_dialogflow(
            request.message,
            request.session_id,
            language
        )

        return {
            "user_message": request.message,
            "language": language,
            **result
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/voice")
async def voice(
    audio: UploadFile = File(...),
    session_id: str = "devi-voice-session",
    language: str = "en"
):
    temp_path = None

    try:
        language = validate_language(language)
        temp_path = await save_upload_to_temp_file(audio)
        transcript = transcribe_audio(temp_path, language, audio.filename)

        if not transcript:
            raise HTTPException(
                status_code=400,
                detail="No speech detected"
            )

        result = send_to_dialogflow(
            transcript,
            session_id,
            language
        )

        return {
            "transcript": transcript,
            "language": language,
            **result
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

        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".wav"
        ) as temp_file:
            temp_path = temp_file.name

        generate_sarvam_audio(
            request.text,
            temp_path,
            language
        )

        return FileResponse(
            temp_path,
            media_type="audio/wav",
            filename="devi_response.wav",
            background=BackgroundTask(
                remove_file_if_exists,
                temp_path
            )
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
    language: str = "en"
):
    input_path = None
    output_path = None

    try:
        language = validate_language(language)
        input_path = await save_upload_to_temp_file(audio)
        transcript = transcribe_audio(input_path, language, audio.filename)

        if not transcript:
            raise HTTPException(
                status_code=400,
                detail="No speech detected"
            )

        result = send_to_dialogflow(
            transcript,
            session_id,
            language
        )

        devi_text = result["devi_response"]

        if not devi_text:
            raise HTTPException(
                status_code=500,
                detail="DEVI did not generate a response"
            )

        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".wav"
        ) as output_file:
            output_path = output_file.name

        generate_sarvam_audio(
            devi_text,
            output_path,
            language
        )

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
                "X-DEVI-Header-Encoding": "uri-component"
            },
            background=BackgroundTask(
                remove_file_if_exists,
                output_path
            )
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

import html
import uuid
from pathlib import Path
from fastapi import Request
from fastapi.responses import Response, FileResponse

TWILIO_AUDIO_DIR = Path("static/twilio_audio")
TWILIO_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

# Keep the selected language for each active phone call.
TWILIO_CALL_LANGUAGES = {}


def twilio_xml(content: str):
    return Response(
        content=f'<?xml version="1.0" encoding="UTF-8"?><Response>{content}</Response>',
        media_type="application/xml"
    )


def twilio_base_url(request: Request):
    forwarded_host = request.headers.get("x-forwarded-host")
    host = forwarded_host or request.headers.get("host")
    forwarded_proto = request.headers.get("x-forwarded-proto", "https")
    return f"{forwarded_proto}://{host}"


def create_twilio_audio(text: str, language: str = "en"):
    filename = f"devi_{uuid.uuid4().hex}.wav"
    output_path = TWILIO_AUDIO_DIR / filename
    generate_sarvam_audio(text, str(output_path), language)

    if not output_path.exists():
        raise RuntimeError("Sarvam audio file was not created.")

    return filename


def twilio_play_and_listen(filename: str, base_url: str, language: str = "en"):
    audio_url = html.escape(
        f"{base_url}/twilio/audio/{filename}",
        quote=True
    )

    action_url = html.escape(
        f"{base_url}/twilio/process",
        quote=True
    )

    speech_language = "kn-IN" if language == "kn" else "en-IN"

    return (
        f'<Gather input="speech" action="{action_url}" '
        f'method="POST" language="{speech_language}" '
        'speechTimeout="auto" actionOnEmptyResult="true" timeout="8">'
        f'<Play>{audio_url}</Play>'
        '</Gather>'
        '<Say voice="alice">I could not hear you. Please try again.</Say>'
        '<Redirect method="POST">/twilio/voice</Redirect>'
    )


@app.get("/twilio/audio/{filename}")
async def twilio_audio(filename: str):
    safe_name = Path(filename).name
    audio_path = TWILIO_AUDIO_DIR / safe_name

    if not audio_path.exists():
        return Response(status_code=404)

    return FileResponse(
        audio_path,
        media_type="audio/wav",
        filename=safe_name
    )


@app.post("/twilio/voice")
async def twilio_voice(request: Request):
    try:
        form = await request.form()
        call_sid = str(form.get("CallSid", "devi-phone-call"))

        # Initial call: offer language selection.
        if call_sid not in TWILIO_CALL_LANGUAGES:
            greeting = (
                "Namaskara amma. Welcome to Devi. "
                "For English, press 1. "
                "Kannadadalli maatanaadalu, dayavittu 2 ottiri."
            )

            filename = create_twilio_audio(greeting, "en")
            base_url = twilio_base_url(request)

            action_url = html.escape(
                f"{base_url}/twilio/language",
                quote=True
            )

            return twilio_xml(
                f'<Gather input="dtmf" numDigits="1" '
                f'action="{action_url}" method="POST" timeout="8">'
                f'<Play>{base_url}/twilio/audio/{filename}</Play>'
                '</Gather>'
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

        return twilio_xml(
            twilio_play_and_listen(filename, base_url, language)
        )

    except Exception as e:
        print("TWILIO VOICE ERROR:", str(e))
        return twilio_xml(
            '<Say voice="alice">Sorry amma, something went wrong. Please try again.</Say>'
            '<Hangup/>'
        )


@app.post("/twilio/language")
async def twilio_language(request: Request):
    try:
        form = await request.form()
        call_sid = str(form.get("CallSid", "devi-phone-call"))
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

        filename = create_twilio_audio(greeting, language)
        base_url = twilio_base_url(request)

        return twilio_xml(
            twilio_play_and_listen(filename, base_url, language)
        )

    except Exception as e:
        print("TWILIO LANGUAGE ERROR:", str(e))
        return twilio_xml(
            '<Say voice="alice">Sorry amma, something went wrong.</Say><Hangup/>'
        )


@app.post("/twilio/process")
async def twilio_process(request: Request):
    try:
        form = await request.form()

        speech = str(form.get("SpeechResult", "")).strip()
        call_sid = str(form.get("CallSid", "devi-phone-call"))

        language = TWILIO_CALL_LANGUAGES.get(call_sid, "en")

        if not speech:
            reply = (
                "Kshamisi amma, nimma maatu sariyagi kelisalilla. "
                "Dayavittu matte heli."
                if language == "kn"
                else
                "Sorry amma, I did not catch that. Could you please say it again?"
            )
        else:
            result = send_to_dialogflow(speech, call_sid, language)
            reply = result.get("devi_response") or (
                "Kshamisi amma, dayavittu matte heli."
                if language == "kn"
                else
                "Sorry amma, I could not understand that. Could you please try again?"
            )

        filename = create_twilio_audio(reply, language)
        base_url = twilio_base_url(request)

        return twilio_xml(
            twilio_play_and_listen(filename, base_url, language)
        )

    except Exception as e:
        print("TWILIO PROCESS ERROR:", str(e))
        return twilio_xml(
            '<Say voice="alice">Sorry amma, something went wrong. Please try again.</Say>'
            '<Hangup/>'
        )
