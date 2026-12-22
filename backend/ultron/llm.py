import json
import time
from collections.abc import AsyncIterator

import httpx

from .config import CLOUD_BACKUPS, GEMINI_URL, OLLAMA_URL, read_api_key

TIMEOUT = httpx.Timeout(90, connect=5)
PAUSE_SECONDS = 300

_paused: dict[str, float] = {}


class LLMError(Exception):
    pass


class ModelBusy(LLMError):
    pass


class OllamaClient:
    name = "local"

    def __init__(self, model: str, think: bool = False):
        self.model = model
        self.think = think

    async def ready(self) -> bool:
        return self.model in await self.models()

    async def models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=3) as http:
                response = await http.get(f"{OLLAMA_URL}/api/tags")
                response.raise_for_status()
                return [item["name"] for item in response.json().get("models", [])]
        except (httpx.HTTPError, ValueError):
            return []

    async def warm_up(self) -> None:
        if await self.ready():
            try:
                async with httpx.AsyncClient(timeout=TIMEOUT) as http:
                    body = {"model": self.model, "messages": [], "keep_alive": "15m", "options": {"num_ctx": 8192}}
                    await http.post(f"{OLLAMA_URL}/api/chat", json=body)
            except httpx.HTTPError:
                pass

    async def stream(self, messages: list[dict], schema: dict | None = None, temperature: float = 0.4) -> AsyncIterator[str]:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": self.think,
            "keep_alive": "15m",
            "options": {"temperature": temperature, "num_ctx": 8192, **({"num_predict": 3000} if self.think else {})},
        }
        if schema:
            body["format"] = schema
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as http:
                async with http.stream("POST", f"{OLLAMA_URL}/api/chat", json=body) as response:
                    if response.status_code != 200:
                        detail = (await response.aread()).decode("utf-8", "replace")
                        raise LLMError(f"Ollama error {response.status_code}: {detail[:200]}")
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        if chunk.get("error"):
                            raise LLMError(f"Ollama error: {chunk['error']}")
                        text = chunk.get("message", {}).get("content", "")
                        if text:
                            yield text
        except httpx.TimeoutException as error:
            raise LLMError("The local model is taking too long. Another program may be using the graphics card.") from error
        except httpx.HTTPError as error:
            raise LLMError("The local model could not be reached. Make sure Ollama is running.") from error


class GeminiClient:
    name = "cloud"

    def __init__(self, model: str):
        self.model = model

    async def ready(self) -> bool:
        return bool(read_api_key())

    async def stream(self, messages: list[dict], schema: dict | None = None, temperature: float = 0.4) -> AsyncIterator[str]:
        key = read_api_key()
        if not key:
            raise LLMError("No Gemini API key is configured.")
        body = gemini_body(messages, schema)
        choices = list(dict.fromkeys([self.model, *CLOUD_BACKUPS]))
        available = [model for model in choices if _paused.get(model, 0) <= time.monotonic()]
        failure = LLMError("Gemini is not responding. Try again later.")
        for model in available or choices[-1:]:
            started = False
            try:
                async for text in self.request(model, key, body, 30 if schema else 10):
                    started = True
                    self.model = model
                    yield text
                if started:
                    return
                failure = LLMError("Gemini returned an empty answer. Please try again.")
            except ModelBusy as error:
                if started:
                    raise
                _paused[model] = time.monotonic() + PAUSE_SECONDS
                failure = error
        raise failure

    async def request(self, model: str, key: str, body: dict, wait: int) -> AsyncIterator[str]:
        url = f"{GEMINI_URL}/models/{model}:streamGenerateContent"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(wait, connect=5)) as http:
                async with http.stream("POST", url, params={"alt": "sse"}, headers={"x-goog-api-key": key}, json=body) as response:
                    if response.status_code != 200:
                        message = gemini_error(response.status_code, await response.aread())
                        raise ModelBusy(message) if response.status_code in (429, 500, 502, 503, 504) else LLMError(message)
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        for candidate in json.loads(line[5:]).get("candidates", []):
                            for part in candidate.get("content", {}).get("parts", []):
                                if part.get("text") and not part.get("thought"):
                                    yield part["text"]
        except httpx.TimeoutException as error:
            raise ModelBusy("Gemini is not responding. Try again later.") from error
        except httpx.HTTPError as error:
            raise LLMError("Gemini could not be reached. Check your internet connection.") from error


def gemini_body(messages: list[dict], schema: dict | None) -> dict:
    config: dict = {"thinkingConfig": {"thinkingLevel": "low"}}
    if schema:
        config["responseFormat"] = {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}
    body = {
        "contents": [
            {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
            for m in messages if m["role"] != "system"
        ],
        "generationConfig": config,
    }
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    return body


def gemini_error(status: int, body: bytes) -> str:
    if status == 429:
        return "The Gemini usage limit was reached. Try again later."
    try:
        detail = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = "unknown error"
    return f"Gemini error {status}: {detail[:200]}"


async def complete(client, messages: list[dict], schema: dict | None = None, temperature: float = 0.0) -> str:
    return "".join([part async for part in client.stream(messages, schema, temperature)]).strip()


async def complete_json(client, messages: list[dict], schema: dict) -> dict:
    text = await complete(client, messages, schema)
    try:
        result = json.loads(text)
    except ValueError as error:
        raise LLMError("The model returned an invalid structured answer.") from error
    if not isinstance(result, dict):
        raise LLMError("The model returned an invalid structured answer.")
    return result
