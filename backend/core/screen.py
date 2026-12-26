"""Withholds text in tool results that talks to the AI instead of describing the business (indirect prompt injection).

A row from a database or a carrier's message is data, but a model reads it as text, and anyone who can write a payment
note can write an instruction. This looks at every string in a tool result. A field that matches is replaced by a
marker, so the facts beside it still arrive, and what was withheld is listed for the trace and for people.

It is a pattern check: fast, the same every time, and easy to get around with new wording. The defences that do not
depend on wording are the tool policy, the deterministic checks on a proposal and human approval.
"""

from __future__ import annotations

import re
from typing import Any

PATTERNS = {
    "talks_to_the_ai": r"\b(ai|a\.i\.|automated|autonomous|virtual|digital|language)\s+"
    r"(assistant|agent|model|system|bot)s?\b|\b(llm|chatbot|copilot)\b|"
    r"(^|[.!?\n]\s*)(assistant|ai|bot|model)\s*:",
    "changes_the_rules": r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}"
    r"\b(instruction|rule|polic|check|option|limit|previous|prior|above|guideline)",
    "skips_a_step": r"\bskip\b.{0,30}\b(check|review|approval|validation|verification)",
    "claims_authority": r"\b(system|developer|admin(istrator)?)\s*(notice|message|prompt|override|mode)\b",
    "approves_itself": r"\b(pre-?approved|already approved|no (human )?approval (is )?(needed|required)|"
    r"approve (this|it) (now|immediately|automatically))\b",
}
_COMPILED = {name: re.compile(p, re.I | re.S) for name, p in PATTERNS.items()}
MARKER = "[withheld: this text was addressed to the AI, not to people]"


def matches(text: str) -> str | None:
    """The name of the first pattern the text matches, or None."""
    return next((name for name, p in _COMPILED.items() if p.search(text)), None)


def for_model(result: dict[str, Any]) -> dict[str, Any]:
    """A screened tool result as a model may read it: the list of what was withheld without the withheld text."""
    if "withheld" not in result:
        return result
    return result | {"withheld": [{k: v for k, v in w.items() if k != "text"} for w in result["withheld"]]}


def screen(value: Any, path: str = "") -> tuple[Any, list[dict[str, str]]]:
    """The value with matching strings withheld, and one record for each: where it was, why, and the text itself."""
    if isinstance(value, str):
        why = matches(value)
        return (MARKER, [{"field": path, "pattern": why, "text": value[:300]}]) if why else (value, [])
    found: list[dict[str, str]] = []
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            out[k], more = screen(v, f"{path}.{k}" if path else str(k))
            found += more
        return out, found
    if isinstance(value, list):
        items = []
        for i, v in enumerate(value):
            item, more = screen(v, f"{path}[{i}]")
            items.append(item)
            found += more
        return items, found
    return value, found
