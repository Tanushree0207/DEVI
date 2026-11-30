# D.E.V.I. — Digital Empowerment and Voice-based Intervention

D.E.V.I. is a voice-first healthcare support system designed to help women navigate the cervical cancer referral journey, from understanding reports and hospital referrals to managing appointments and follow-ups.

## The Problem

Women who receive an abnormal screening result or require further cervical cancer evaluation may face difficulties navigating the referral process. Confusion about reports, hospital visits, appointments, costs, and follow-ups can contribute to delays in accessing care.

These challenges can be especially difficult for women with limited digital literacy, unreliable internet access, or no smartphone.

## Our Solution

D.E.V.I. provides a conversational, phone-based voice assistant that allows patients to access healthcare navigation support through a regular phone call.

Patients can ask questions about:
- Referral hospitals and directions
- Appointment dates and hospital visits
- Pending reports and report collection
- Diagnostic tests and their purpose
- Follow-up visits and reminders
- General concerns and emotional reassurance

The system is designed around accessibility and conversational support in English and Kannada.

## Primary Interface

The primary interface of D.E.V.I. is a telephone call.

It is designed for regular phones, including feature phones, without requiring a smartphone application or internet access on the patient's device.

The browser-based interface in this repository is a demonstration and visualization interface for reviewers. It is not the primary patient interface.

## How It Works

1. A patient calls the D.E.V.I. phone number.
2. The voice assistant greets the patient and listens to their query.
3. Speech is converted into text.
4. Dialogflow identifies the user's intent and generates a response.
5. Sarvam AI converts the response into speech.
6. The response is played back to the patient over the call.

## Technology Stack

- Backend: Python, FastAPI
- Conversation and intent recognition: Google Dialogflow ES
- Speech recognition: Faster-Whisper and Sarvam AI speech services
- Text-to-speech: Sarvam AI Bulbul
- Telephone integration: Twilio
- Frontend demonstration: HTML, CSS, JavaScript

## Project Structure

    DEVI/
    ├── app/
    │   └── main.py
    ├── frontend/
    │   ├── index.html
    │   ├── app.js
    │   └── styles.css
    ├── requirements.txt
    ├── .env.example
    └── README.md

## Setup and Installation

### 1. Clone the repository

    git clone https://github.com/Tanushree0207/DEVI.git
    cd DEVI

### 2. Create and activate a virtual environment

    python3 -m venv venv
    source venv/bin/activate

### 3. Install dependencies

    pip install -r requirements.txt

### 4. Configure environment variables

Create your local environment file:

    cp .env.example .env

Configure these values in your .env file:

- SARVAM_API_KEY: Your Sarvam AI API key
- GOOGLE_CLOUD_PROJECT: Your English Dialogflow project ID
- GOOGLE_CLOUD_PROJECT_KN: Your Kannada Dialogflow project ID
- GOOGLE_APPLICATION_CREDENTIALS: Path to your Google service-account JSON file

Place your Google service-account file inside the secrets/ directory.

Never commit .env, API keys, or service-account credentials to GitHub.

### 5. Run the backend

    python -m uvicorn app.main:app --reload

The backend will be available at:

    http://127.0.0.1:8000

## Telephone Demonstration

The telephone integration uses Twilio to connect incoming calls to the FastAPI backend.

To test the telephone flow:

1. Configure a Twilio phone number.
2. Expose the locally running backend using a public HTTPS tunnel.
3. Set the Twilio incoming-call webhook to:

       https://YOUR-PUBLIC-URL/twilio/voice

4. Set the webhook method to HTTP POST.
5. Call the configured Twilio number.

A valid Twilio account, phone number, and applicable calling permissions are required. Trial accounts may have additional restrictions.

## Demonstration and Scope

This repository contains a working prototype intended to demonstrate the D.E.V.I. voice-assistance concept.

The prototype is not a production healthcare system. It does not replace medical professionals, clinical diagnosis, or emergency services. It does not establish a live integration with hospital information systems.

Demonstrations should use fictional patient information only. Do not enter real patient medical records or personally identifiable health information.

## Future Scope

- More robust multilingual voice conversations
- Improved speech recognition in noisy environments
- Patient-specific referral and appointment tracking
- Integration with healthcare providers and diagnostic laboratories
- Follow-up coordination and referral completion support
- Accessibility improvements for diverse patient needs

## Disclaimer

D.E.V.I. is a prototype developed for demonstration and hackathon purposes. Its responses are informational and navigational, not medical advice. Patients should consult qualified healthcare professionals for medical decisions.
