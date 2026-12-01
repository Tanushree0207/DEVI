# D.E.V.I. — Digital Empowerment and Voice-based Intervention

D.E.V.I. is a voice-first healthcare referral support system designed to help women navigate the cervical cancer referral journey after an abnormal screening or suspected diagnosis — connecting patients on ordinary telephones with diagnostic laboratories and receiving hospital doctors through one shared backend and patient database.

---

## Key Interfaces

### 1. Patient Voice Assistant (Primary Patient Interface)
The primary interface for patients is a **telephone call** (accessible on ordinary mobile phones and feature phones without a smartphone or internet access).
- Supports **English** and **Kannada (`ಕನ್ನಡ`)** with DTMF language routing (`1` for English, `2` for Kannada) over Twilio.
- Connects callers to the **shared patient database** after identity verification (Patient ID or registered phone number + 4-digit PIN or birth year) to answer:
  - Whether a diagnostic report has been uploaded
  - Which hospital they are referred to and current referral status
  - Scheduled appointment dates and next steps
  - Forgotten Patient ID recovery after verification
- Preserves Dialogflow ES conversational guidance for general cervical screening questions, Faster-Whisper (English STT), Sarvam Saaras (Kannada STT), and Sarvam Bulbul TTS (`neha_en_customer` / `chaitra_kn_conversation`).
- Includes a browser-based **Voice Demonstration Interface** at `/` for live testing and visualization.

### 2. Unified D.E.V.I. Healthcare Portal (`/portal`)
One unified web application with **two role-based logins** backed by the same FastAPI server and patient database:

- **Diagnostic Staff Login (`diagnostic` role)**
  - Search patients by unique Patient ID (`DEVI-1001`, etc.)
  - View **minimum** patient identity details only (doctor clinical notes and private details are restricted)
  - Upload PDF, PNG, JPG, or JPEG diagnostic reports (validated by extension, MIME type, magic bytes, and size limit)
  - Link reports to the Patient ID, record report type/metadata, and view upload confirmation and history
- **Doctor / Hospital Staff Login (`doctor` role)**
  - View hospital referral queue and KPI counts across all six statuses:
    `Referred` · `Awaiting diagnostic report` · `Report available` · `Appointment scheduled` · `Patient arrived` · `Follow-up required`
  - Search and filter pending referrals and coordinator follow-up flags
  - View full referral details, appointment dates, and authorised diagnostic report upload dates
  - Open or download authorised report files securely via role-protected endpoints (report files are never exposed as public static assets)
  - Update referral status, mark patient hospital arrival, schedule appointments, and flag patients requiring coordinator follow-up

---

## Shared Patient Database & Portal-to-Voice Integration

- **Database Layer**: Modular SQLAlchemy 2.x ORM (`app/models.py`, `app/database.py`) supporting **PostgreSQL** in Docker Compose and **SQLite** for lightweight local runs.
- **File Storage**: Diagnostic report files are stored outside the public web root (`UPLOAD_DIR`) using generated UUID filenames; the database stores only file references and metadata.
- **Voice-to-Database Verification**:
  - Neither a Patient ID nor a caller phone number alone unlocks sensitive medical/referral details.
  - Callers must verify identity using their **4-digit verification PIN** or **birth year** (up to 3 attempts per session).
  - Unverified callers receive non-sensitive general guidance only.
  - Once verified, updates made by diagnostic staff (report upload) or doctors (appointment date, arrival, status) are immediately reflected in D.E.V.I.'s voice responses.

---

## Technology Stack

- **Backend**: Python 3.11, FastAPI, Uvicorn, SQLAlchemy 2.x, Psycopg 3
- **Database**: PostgreSQL 16 (Docker Compose) / SQLite (local fallback)
- **Conversation & Intent Recognition**: Google Dialogflow ES (English & Kannada projects) + DB-backed referral query engine
- **Speech Recognition**: Faster-Whisper (English) and Sarvam AI `saaras:v4` (Kannada)
- **Text-to-Speech**: Sarvam AI `bulbul:v4-flash` (`neha_en_customer`, `chaitra_kn_conversation`)
- **Telephone Integration**: Twilio Programmable Voice (`/twilio/voice`, `/twilio/language`, `/twilio/process`)
- **Frontend**: HTML, CSS, JavaScript (`/` Voice Demo and `/portal` Unified Healthcare Portal)
- **Containers**: Docker & Docker Compose

---

## Architecture Overview

```text
Telephone Caller (Twilio) / Web Voice Demo (/)
                  │
                  ▼
      FastAPI Backend (app/main.py)
   ┌──────────────┼──────────────┐
   ▼              ▼              ▼
Voice/Twilio   Portal APIs    Static UI
(/chat, /voice, (/api/auth,   (/, /portal)
 /twilio/*)     /api/diagnostic,
   │            /api/doctor)
   │              │
   ▼              ▼
Shared Patient Database (PostgreSQL / SQLite)
+ Private Report File Storage (UPLOAD_DIR)
```

---

## Project Structure

```text
DEVI/
├── app/
│   ├── __init__.py
│   ├── auth.py               # PBKDF2 password/PIN hashing, HMAC bearer tokens, RBAC
│   ├── config.py             # Environment configuration and demo-mode checks
│   ├── database.py           # SQLAlchemy engine, session lifecycle, health checks
│   ├── init_db.py            # Standalone DB schema & seed CLI
│   ├── main.py               # FastAPI app, voice/Twilio routes, router registration
│   ├── models.py             # User, Patient, DiagnosticReport, CallSession ORM models
│   ├── schemas.py            # Role-scoped Pydantic request/response schemas
│   ├── seed.py               # Idempotent synthetic demo data seeding
│   ├── storage.py            # Magic-byte & size-validated private report storage
│   ├── voice_service.py      # Caller verification & DB-backed EN/KN voice responses
│   └── routers/
│       ├── auth_router.py
│       ├── diagnostic_router.py
│       ├── doctor_router.py
│       └── voice_router.py
├── frontend/
│   ├── index.html            # Voice assistant demo interface
│   ├── styles.css
│   ├── app.js
│   ├── portal.html           # Unified Diagnostic & Doctor healthcare portal
│   ├── portal.css
│   └── portal.js
├── tests/
│   └── test_devi_integration.py
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

---

## Setup and Running the Application

### Option A: Docker Compose (Recommended)

1. Copy the environment template and fill in your credentials (optional for demo mode):

   ```bash
   cp .env.example .env
   ```

2. Place your Google service-account JSON file inside `secrets/devi-service-account.json` if using Dialogflow.

3. Build and start PostgreSQL + the FastAPI backend + frontend:

   ```bash
   docker compose up --build
   ```

4. Access the application:
   - Patient Voice Demo: `http://localhost:8000/`
   - Unified Healthcare Portal: `http://localhost:8000/portal`
   - Health Check: `http://localhost:8000/health`

Database records persist in the `postgres-data` volume and uploaded diagnostic files persist in the `report-uploads` volume across container restarts.

### Option B: Local Python Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m app.init_db
python -m uvicorn app.main:app --reload
```

---

## Environment Variables & External APIs

See `.env.example` for all supported variables:
- `SARVAM_API_KEY`: Required for live Sarvam TTS (`bulbul:v4-flash`) and Kannada STT (`saaras:v4`).
- `GOOGLE_CLOUD_PROJECT`: English Dialogflow ES project ID.
- `GOOGLE_CLOUD_PROJECT_KN`: Kannada Dialogflow ES project ID.
- `GOOGLE_APPLICATION_CREDENTIALS`: Path to Google service-account JSON inside `secrets/`.
- `DATABASE_URL`: PostgreSQL URL in Docker Compose; defaults to SQLite (`./data/devi.db`) locally.
- `AUTH_SECRET_KEY`: Random hex secret used to sign portal bearer tokens.
- `UPLOAD_DIR`: Private directory where diagnostic files are stored.
- `SEED_DEMO_DATA`, `DEMO_DIAGNOSTIC_PASSWORD`, `DEMO_DOCTOR_PASSWORD`: Controls synthetic demo data seeding.

If external AI/telephony keys are omitted, the backend starts in **demo mode**, keeping the portal, database, authentication, report uploads, and verified patient lookup operational while clearly reporting integration status at `/health`.

Never commit `.env`, `secrets/`, service-account files, API keys, or real patient data to GitHub.

---

## Synthetic Demonstration Credentials & Sample Patients

All seeded records are **synthetic demonstration data only** (no real patient information):

| Portal Role | Username | Password Source |
| --- | --- | --- |
| Diagnostic Staff | `diag.asha` | `DEMO_DIAGNOSTIC_PASSWORD` in `.env` (`.env.example`: `DeviDiag!Demo2026`) |
| Doctor / Hospital Staff | `dr.kavya` | `DEMO_DOCTOR_PASSWORD` in `.env` (`.env.example`: `DeviDoc!Demo2026`) |

Sample synthetic patients seeded for testing voice verification & portal workflows:
- `DEVI-1001` — Lakshmi Devi (Demo), Kannada (`kn`), Phone `+919000001001`, PIN `1122`, Birth Year `1978`, Status: `Awaiting diagnostic report`
- `DEVI-1002` — Meenakshi Gowda (Demo), English (`en`), Phone `+919000001002`, PIN `2233`, Birth Year `1982`, Status: `Report available` (sample PDF pre-linked)
- `DEVI-1003` — Kavitha Rao (Demo), Kannada (`kn`), Phone `+919000001003`, PIN `3344`, Birth Year `1975`, Status: `Appointment scheduled`
- `DEVI-1004` — Shanthamma Patil (Demo), Kannada (`kn`), Phone `+919000001004`, PIN `4455`, Birth Year `1969`, Status: `Referred`
- `DEVI-1005` — Radha Nair (Demo), English (`en`), Phone `+919000001005`, PIN `5566`, Birth Year `1986`, Status: `Patient arrived`
- `DEVI-1006` — Parvati Shetty (Demo), Kannada (`kn`), Phone `+919000001006`, PIN `6677`, Birth Year `1973`, Status: `Follow-up required`

---

## Telephone Demonstration (Twilio)

1. Configure a Twilio phone number.
2. Expose the running backend over HTTPS (e.g., via a tunnel).
3. Set the Twilio incoming-call webhook to `https://YOUR-PUBLIC-URL/twilio/voice` (`HTTP POST`).
4. Press `1` for English or `2` for Kannada, then ask general questions or check verified patient referral/report status.

---

## Running Automated Tests

```bash
DEVI_SKIP_WHISPER_PRELOAD=true ./venv/bin/pytest -v
```

---

## Implemented vs. Planned Features & Current Limitations

### Implemented
- Unified portal (`/portal`) with role-based login (`diagnostic` and `doctor`), PBKDF2 password hashing, and signed bearer tokens.
- Shared SQLAlchemy database (`patients`, `diagnostic_reports`, `users`, `call_sessions`) with PostgreSQL Compose config and SQLite local support.
- Secure PDF/PNG/JPEG upload validation and private storage outside `/static`.
- Doctor dashboard search, status filtering across all 6 referral stages, arrival marking, appointment updates, follow-up flagging, and authenticated report open/download.
- Voice-to-database integration across `/chat`, `/voice`, `/voice-reply`, `/twilio/*`, and `/api/voice/*` with PIN/birth-year identity verification and English/Kannada responses.

### Current Limitations & Future Scope
- This is a prototype demonstration system, **not** a production clinical record platform and does not claim HIPAA/ABDM regulatory compliance or live hospital EMR/HIS integration.
- Automated outbound reminder calls/SMS to patients flagged for follow-up are planned for future development.
- Multi-facility tenant isolation and Alembic versioned migrations are planned for future iterations.
- Do not enter real patient medical records or personally identifiable health information.

## Disclaimer

D.E.V.I. is a prototype developed for demonstration purposes. Its responses are informational and navigational, not medical advice or clinical diagnosis. Patients should consult qualified healthcare professionals for medical decisions.
