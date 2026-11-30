
import os
from dotenv import load_dotenv
from sarvamai import SarvamAI
from sarvamai.play import save

load_dotenv()

client = SarvamAI(
    api_subscription_key=os.getenv("SARVAM_API_KEY")
)

response = client.text_to_speech.convert(
    text="ಸರಿ ಅಮ್ಮಾ, ಚಿಂತಿಸಬೇಡಿ. ನಾನು ನಿಮಗೆ ಸಹಾಯ ಮಾಡಲು ಇಲ್ಲಿದ್ದೇನೆ. ನಾವು ಒಂದೊಂದೇ ಹಂತವಾಗಿ ಮುಂದುವರಿಯೋಣ.",
    language_code="kn-IN",
    model="bulbul:v4-flash",
    speaker="chaitra_kn_conversation",
    pace=1.0
)

save(response, "devi_sarvam_kannada.wav")

print("DEVI's Kannada voice is ready!")
