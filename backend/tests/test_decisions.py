"""Every number in a decision record comes from the committed JSON of its bake-off."""

from __future__ import annotations

import pytest

from core import decisions

WRITTEN = [n for n, (_, f) in decisions.QUESTIONS.items() if (decisions.RECORDS / f).exists()]
NEEDED = {"Context", "Options", "How we tested", "Results", *decisions.SHOWN}


@pytest.mark.parametrize("name", WRITTEN)
def test_the_record_holds_the_table_the_json_gives(name: str) -> None:
    text = (decisions.RECORDS / decisions.QUESTIONS[name][1]).read_text(encoding="utf-8")
    block = text.split(decisions.START)[1].split(decisions.END)[0].strip()
    assert block == decisions.generated(name), "run eval/lab/records.py"
    assert set(decisions.sections(text)) >= NEEDED


def test_a_question_without_results_says_so() -> None:
    cards = {c["id"]: c for c in decisions.cards()}
    assert set(cards) == set(decisions.QUESTIONS)
    for name, card in cards.items():
        measured = decisions.summary(name) is not None
        assert card["status"] == ("measured" if measured else "designed, not built")
        assert bool(card["tables"]) == measured
