"""Provider-agnostic LLM adapter: Gemini + Custom HTTP agent endpoint."""
import os
import json
import urllib.request
import urllib.error
from dotenv import load_dotenv

load_dotenv()

class GeminiProvider:
    def __init__(self):
        from google import genai
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY missing in .env")
        self.client = genai.Client(api_key=key)
        self.model = "gemini-3.5-flash-lite"

    def generate(self, prompt: str, meta: dict | None = None) -> str:
        # Precision instruction appended if not already present
        system_hint = (
            "\n\n[Formatting rule: Be specific, concrete, and actionable. "
            "Do not give generic frameworks or filler. Answer directly based on the context provided.]"
        )
        full_prompt = prompt if "[Formatting rule:" in prompt else prompt + system_hint
        resp = self.client.models.generate_content(
            model=self.model, contents=full_prompt
        )
        return (resp.text or "").strip()

class CustomHTTPProvider:
    def __init__(self, endpoint: str, api_key: str = ""):
        if not endpoint or not endpoint.startswith("http"):
            raise RuntimeError("Valid HTTP/HTTPS endpoint URL is required.")
        self.endpoint = endpoint
        self.api_key = api_key

    def _build_payload(self, prompt: str, meta: dict | None) -> dict:
        url = self.endpoint
        if "api/generate" in url:
            payload = {"model": "llama3", "prompt": prompt, "stream": False}
        elif "/v1/chat/completions" in url or "openai" in url.lower():
            payload = {
                "model": "default",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
            }
        else:
            payload = {"prompt": prompt}
        if meta:
            payload["task"] = meta
        return payload

    def _extract_text(self, raw: str) -> str:
        try:
            parsed = json.loads(raw)
        except Exception:
            return raw.strip()
        if isinstance(parsed, dict):
            if "output" in parsed:
                return str(parsed["output"]).strip()
            if "response" in parsed:
                return str(parsed["response"]).strip()
            if "text" in parsed:
                return str(parsed["text"]).strip()
            if "choices" in parsed and parsed["choices"]:
                msg = parsed["choices"][0].get("message", {})
                return str(msg.get("content", "")).strip()
        return raw.strip()

    def generate(self, prompt: str, meta: dict | None = None) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = self._build_payload(prompt, meta)
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.endpoint, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return self._extract_text(raw)
        except urllib.error.URLError as e:
            raise RuntimeError(f"Could not reach agent endpoint: {e}")
        except Exception as e:
            raise RuntimeError(f"Custom agent error: {e}")

    def test_connection(self) -> tuple[bool, str]:
        try:
            out = self.generate("Reply with exactly: OK", meta={"test": True})
            return True, f"Connected. Reply: {out[:80]}"
        except Exception as e:
            return False, str(e)

class MockProvider:
    def generate(self, prompt: str, meta: dict | None = None) -> str:
        return json.dumps({
            "tasks": [
                {"title": "Research target audience", "capability": "research", "depends_on": []},
                {"title": "Write launch copy", "capability": "copywriting", "depends_on": ["Research target audience"]},
                {"title": "Design launch visuals", "capability": "design", "depends_on": ["Write launch copy"]},
            ]
        })

def get_provider(provider_name: str = "gemini", endpoint: str = "", api_key: str = ""):
    if provider_name == "gemini":
        try:
            return GeminiProvider()
        except Exception:
            return MockProvider()
    elif provider_name == "custom":
        return CustomHTTPProvider(endpoint=endpoint, api_key=api_key)
    else:
        raise ValueError(f"Unknown provider: {provider_name}")