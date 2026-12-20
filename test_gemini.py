import os
from dotenv import load_dotenv
from google import genai

load_dotenv()
key = os.getenv("GEMINI_API_KEY")
assert key, "GEMINI_API_KEY missing in .env"

client = genai.Client(api_key=key)
response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents="Reply with exactly: Arkairos online."
)
print(response.text)