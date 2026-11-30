from faster_whisper import WhisperModel

print("Loading DEVI's speech recognition model...")

model = WhisperModel("small", device="cpu", compute_type="int8")

print("Transcribing English audio...")

segments, info = model.transcribe(
    "english_test.mp3",
    language="en"
)

print("\nDEVI heard:")
for segment in segments:
    print(segment.text)

print("\nTranscription complete!")
