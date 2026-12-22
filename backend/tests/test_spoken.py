import asyncio

import pytest

from ultron import spoken, voice
from ultron.llm import LLMError

ANSWER = """**Cause**: `getUserId()` returns a promise.

```js
const id = await getUserId()
```

| Call | Result |
|---|---|
| a | b |

See [the docs](https://example.com/a) or https://example.com/b
"""


class Model:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    async def stream(self, messages, schema=None, temperature=0.4):
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        yield self.reply


def test_code_tables_and_addresses_are_not_read():
    text = spoken.without_model(ANSWER)
    assert "get User Id returns a promise." in text
    assert "The code is on screen." in text
    for hidden in ("await", "```", "|", "http", "`", "*"):
        assert hidden not in text


def test_short_answers_are_read_as_they_are():
    model = Model("changed")
    assert asyncio.run(spoken.prepare("It is saved.", model)) == "It is saved."
    assert model.calls == 0


def test_structured_answers_are_rewritten_and_cleaned():
    assert asyncio.run(spoken.prepare(ANSWER, Model("Add `await`. **Done**"))) == "Add await. Done."


@pytest.mark.parametrize("model", [None, Model(LLMError("down")), Model("")])
def test_reading_works_without_the_model(model):
    assert "returns a promise" in asyncio.run(spoken.prepare(ANSWER, model))


def test_sentences():
    assert voice.sentences("One. Two?  Three!") == ["One.", "Two?", "Three!"]
    assert voice.sentences("...") == []
