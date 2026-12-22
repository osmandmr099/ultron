import asyncio

import pytest

from ultron import llm
from ultron.llm import GeminiClient, LLMError, ModelBusy, complete

MESSAGES = [{"role": "system", "content": "rules"}, {"role": "user", "content": "hi"}]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(llm, "_paused", {})
    tried = []

    def behave(rules):
        async def request(self, model, key, body, wait):
            tried.append(model)
            result = rules.get(model, "fine")
            if isinstance(result, Exception):
                raise result
            yield result

        monkeypatch.setattr(GeminiClient, "request", request)
        return tried

    return behave


def ask(gemini):
    return asyncio.run(complete(gemini, MESSAGES))


def test_busy_model_is_replaced_and_skipped_next_time(client):
    tried = client({"main": ModelBusy("busy")})
    gemini = GeminiClient("main")
    assert ask(gemini) == "fine"
    assert gemini.model == llm.CLOUD_BACKUPS[0]
    ask(GeminiClient("main"))
    assert tried == ["main", llm.CLOUD_BACKUPS[0], llm.CLOUD_BACKUPS[0]]


def test_wrong_key_is_reported_without_retries(client):
    tried = client({"main": LLMError("API key not valid")})
    with pytest.raises(LLMError, match="not valid"):
        ask(GeminiClient("main"))
    assert tried == ["main"]


def test_all_models_busy(client):
    client({model: ModelBusy("busy") for model in ["main", *llm.CLOUD_BACKUPS]})
    with pytest.raises(LLMError, match="busy"):
        ask(GeminiClient("main"))


def test_system_prompt_is_sent_separately():
    body = llm.gemini_body(MESSAGES, None)
    assert body["systemInstruction"]["parts"][0]["text"] == "rules"
    assert len(body["contents"]) == 1
