import os
from dotenv import load_dotenv
from google.cloud import texttospeech
from google.api_core.client_options import ClientOptions

def test_tts():
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY")
    client_options = ClientOptions(api_key=api_key)
    client = texttospeech.TextToSpeechClient(client_options=client_options)
    
    synthesis_input = texttospeech.SynthesisInput(text="Hello, this is a test of Google Cloud Text to Speech.")
    voice = texttospeech.VoiceSelectionParams(
        language_code="en-US",
        name="en-US-Journey-F" # Journey voices are high quality paid voices
    )
    audio_config = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.MP3
    )
    
    response = client.synthesize_speech(
        input=synthesis_input, voice=voice, audio_config=audio_config
    )
    
    with open("test_tts.mp3", "wb") as out:
        out.write(response.audio_content)
    print("Success")

if __name__ == "__main__":
    test_tts()
