from evaluation.run import score
from ultron.prompts import ACTION, PROMPT_VERSIONS, ROUTER


def check(expected, text):
    result = score(expected, text)
    return result["correct_format"], result["main_label"], result["all_fields"]


def test_scoring_separates_answer_and_format():
    expected = {"intent": "chat", "private": False}
    assert check(expected, '{"intent": "chat", "private": false}') == (True, True, True)
    assert check(expected, '{"intent": "chat", "private": "false"}') == (False, True, True)
    assert check(expected, '```json\n{"intent": "chat", "private": false}\n```') == (False, True, True)
    assert check(expected, '{"intent": "chat", "private": true}') == (True, True, False)
    assert check(expected, "I think it is chat") == (False, False, False)


def test_equal_addresses_match():
    expected = {"action": "open_website", "target": "github.com"}
    assert check(expected, '{"action": "open_website", "target": "https://GitHub.com/"}') == (True, True, True)


def test_examples_are_not_in_the_test_set():
    import json
    from pathlib import Path

    cases = json.loads((Path(__file__).parents[1] / "evaluation" / "testset.json").read_text(encoding="utf-8"))
    for task, prompt in (("router", ROUTER), ("action", ACTION)):
        inputs = {case["input"].lower() for case in cases[task]}
        assert not inputs & {question.lower() for question, _ in prompt.examples}
        assert set(PROMPT_VERSIONS[task]) == {"zero_shot", "few_shot", "refined"}
