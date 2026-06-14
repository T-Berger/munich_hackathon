import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

def test_gemini_audio():
    load_dotenv()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    
    script = "Hello, this is a test of the Gemini audio generation capabilities."
    
    response = client.models.generate_content(
        model='gemini-2.5-flash',
        contents=f"Please read the following script naturally, with a professional voice: '{script}'",
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Aoede"  # Aoede, Puck, Charon, Kore, Fenrir, Leda
                    )
                )
            )
        )
    )
    
    for part in response.candidates[0].content.parts:
        if part.inline_data:
            with open("test_audio.mp3", "wb") as f:
                f.write(part.inline_data.data)
            print("Successfully saved Gemini audio to test_audio.mp3")
            return
    print("No audio found in response.")

if __name__ == "__main__":
    test_gemini_audio()
