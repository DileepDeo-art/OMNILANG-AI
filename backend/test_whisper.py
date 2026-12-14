
from faster_whisper import WhisperModel

print("Loading Faster-Whisper model...")

model = WhisperModel(
    "base",
    device="cpu",
    compute_type="int8"
)

print("Model loaded successfully!")

audio_path = input("Enter audio file path: ")

segments, info = model.transcribe(
    audio_path,
    beam_size=5
)

print("\nDetected language:", info.language)
print("Language probability:", info.language_probability)

print("\n========== TRANSCRIPTION ==========")

for segment in segments:
    print(segment.text)

print("\n===================================")
