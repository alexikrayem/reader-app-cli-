import os
from google import genai
from dotenv import load_dotenv

load_dotenv()

def list_models():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("API key not found")
        return
    
    client = genai.Client(api_key=api_key)
    print("Available models:")
    try:
        # Just print everything to be sure
        for model in client.models.list():
            print(f"- {model}")
    except Exception as e:
        print(f"Error listing models: {e}")

if __name__ == "__main__":
    list_models()
