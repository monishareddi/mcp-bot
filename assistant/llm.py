# Free models: Ollama (runs on this computer) or Gemini (free tier).
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field


class LLMError(Exception):
    pass


class LLMTimeout(LLMError):
    pass


@dataclass
class Call:
    name: str
    arguments: dict
    id: str = ""


@dataclass
class Reply:
    text: str
    message: dict  # exactly what the model sent, to go back into the history
    calls: list = field(default_factory=list)


def post(url, body, headers=None, timeout=900):
    request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def parse_arguments(value):
    if isinstance(value, str):
        try:
            value = json.loads(value or "{}")
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def clean(text):
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


class Ollama:
    def __init__(self):
        self.model = os.environ.get("OLLAMA_MODEL") or "qwen3:8b"
        self.url = (os.environ.get("OLLAMA_URL") or "http://localhost:11434").rstrip("/")
        self.label = f"Ollama, {self.model}"

    def chat(self, messages, tools):
        try:
            body = post(f"{self.url}/api/chat", {
                "model": self.model, "messages": messages, "tools": tools, "stream": False,
                "think": False, "keep_alive": "30m",
                # Ollama's default context is too short for the tool list plus results.
                "options": {"num_ctx": 16384, "temperature": 0.2}})
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:300]
            if error.code == 404:
                raise LLMError(f"The model isn't downloaded yet. Run: ollama pull {self.model}") from error
            raise LLMError(f"Ollama error {error.code}: {detail}") from error
        except TimeoutError as error:
            raise LLMTimeout("Ollama took over 15 minutes. Try OLLAMA_MODEL=qwen3:4b in .env") from error
        except OSError as error:
            raise LLMError("Can't reach Ollama. Install it from https://ollama.com and open it.") from error
        message = body["message"]
        calls = [Call(c["function"]["name"], parse_arguments(c["function"].get("arguments")))
                 for c in message.get("tool_calls") or []]
        return Reply(clean(message.get("content")), message, calls)

    def tool_message(self, call, text):
        return {"role": "tool", "tool_name": call.name, "content": text}


class Gemini:
    URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    WAITS = (10, 25, 45)

    def __init__(self):
        self.key = os.environ.get("GEMINI_API_KEY")
        if not self.key:
            raise LLMError("Put GEMINI_API_KEY in your .env file first")
        self.model = os.environ.get("GEMINI_MODEL") or "gemini-3.6-flash"
        self.label = f"Gemini, {self.model}"

    def chat(self, messages, tools):
        body = {"model": self.model, "messages": messages, "tools": tools}
        for wait in (*self.WAITS, None):
            try:
                answer = post(self.URL, body, {"Authorization": f"Bearer {self.key}"}, timeout=120)
                break
            except urllib.error.HTTPError as error:
                detail = error.read().decode(errors="replace")[:300]
                if error.code in (429, 500, 503) and wait is not None:
                    print(f"  Gemini is busy or at its limit ({error.code}). Retrying in {wait}s...")
                    time.sleep(wait)
                    continue
                hint = {400: "Check the API key.", 403: "This key isn't allowed. Create a new one.",
                        404: "Model not found. Set GEMINI_MODEL to a current name.",
                        429: "Free limit reached. Try later, or use LLM_PROVIDER=ollama."}.get(error.code, "")
                raise LLMError(f"Gemini error {error.code}. {hint} {detail}") from error
            except OSError as error:
                raise LLMError(f"Can't reach Gemini: {error}") from error
        if not answer.get("choices"):
            raise LLMError("Gemini sent an empty answer")
        message = answer["choices"][0]["message"]
        calls = [Call(c["function"]["name"], parse_arguments(c["function"].get("arguments")), c["id"])
                 for c in message.get("tool_calls") or []]
        return Reply(clean(message.get("content")), message, calls)

    def tool_message(self, call, text):
        return {"role": "tool", "tool_call_id": call.id, "content": text}


def make():
    name = (os.environ.get("LLM_PROVIDER") or "ollama").lower()
    if name not in ("ollama", "gemini"):
        raise LLMError("LLM_PROVIDER must be ollama or gemini")
    return Ollama() if name == "ollama" else Gemini()
