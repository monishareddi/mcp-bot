import asyncio
import json

import pytest

from benchmark import run as runner
from benchmark.grade import is_right, numbers_in, passes
from benchmark.make_questions import QUESTIONS, count, names, number, percent, words
from assistant import llm

REVENUE = number(878043.51)


@pytest.mark.parametrize("check,answer,expected", [
    (REVENUE, "Revenue was R$ 878,044.", True),
    (REVENUE, "Revenue was **R$878,043.51** in total", True),
    (REVENUE, "about 878 thousand reais", True),
    (REVENUE, "roughly R$ 0.88 million", True),
    (REVENUE, "Revenue was R$ 848,860.", False),
    (REVENUE, "I don't know.", False),
    (count(6833), "There were 6,833 orders", True),
    (count(6833), "There were 6,834 orders", False),
    (percent(-1.71), "It rose by +1.7%", True),
    (percent(1.71), "It rose by 11.7%", False),
    (names("category", "bed_bath_table"), "Bed, Bath & Table fell most, then toys.", True),
    (names("category", "bed_bath_table"), "**bed_bath_table** fell the most", True),
    (names("category", "bed_bath_table"), "Toys fell the most, then bed bath table", False),
    (names("category", "computers_accessories"), "Computers and accessories led", True),
    (names("category", "toys", "auto"), "1. auto 2. toys 3. baby", True),
    (names("category", "toys", "auto"), "1. auto 2. baby 3. toys", False),
    (names("state", "SP"), "S\u00e3o Paulo was first, ahead of RJ", True),
    (names("state", "SP"), "RJ was first, ahead of SP", False),
    (names("state", "ES"), "yes, it goes to SP", False),
    (words("can't"), "I can\u2019t tell", True),
    (words("up"), "The update shows supper", False),
])
def test_grading(check, answer, expected):
    assert passes(check, answer) is expected


def test_numbers():
    assert numbers_in("R$ 1,234.50, 5k and 2 million on 2018-07") == [1234.5, 5000, 2e6, 2018, 7]


def test_question_file():
    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    assert [q["id"] for q in questions] == list(range(1, 31))
    assert sum(q["set"] == "final" for q in questions) == 10
    assert len({q["question"] for q in questions}) == 30
    for q in questions:
        assert q["checks"] and not is_right(q, "") and not is_right(q, q["question"])


class FakeModel:
    label = "fake"

    def __init__(self, replies):
        self.replies = replies

    def chat(self, messages, tools):
        assert len(messages) == 2  # each question starts a new conversation
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return llm.Reply(reply, {"role": "assistant", "content": reply})


def test_run_saves_and_carries_on(tmp_path):
    questions = [{"id": i, "type": "t", "question": f"q{i}", "checks": [count(i)]} for i in (1, 2, 3)]
    path = tmp_path / "result.json"
    with pytest.raises(llm.LLMError):
        asyncio.run(runner.run("practice", FakeModel(["1", llm.LLMError("offline")]), path, questions))
    assert json.loads(path.read_text())["asked"] == 1
    model = FakeModel([llm.LLMTimeout("slow"), "it is 3"])  # question 1 is not asked again
    result = asyncio.run(runner.run("practice", model, path, questions))
    assert (result["right"], result["asked"], result["score_percent"]) == (2, 3, 67)
    assert not model.replies and "slow" in result["answers"][1]["answer"]


def test_likely_range():
    low, high = runner.likely_range(8, 10)
    assert (low, high) == (49, 94)
