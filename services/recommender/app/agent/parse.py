"""Strict parsing of LLM tool output. Everything from the model is untrusted input."""

import re
from dataclasses import dataclass

from app.tags import parse_tag

_COLON_SPACES = re.compile(r"\s*:\s*")

MAX_PICKS = 4
MAX_REASON_CHARS = 200


class BadOutput(ValueError):
    pass


@dataclass(frozen=True)
class AgentDecision:
    action: str
    picks: list[int]
    reasons: dict[int, str]


@dataclass(frozen=True)
class Intent:
    required: frozenset[str]
    excluded: frozenset[str]
    preferred: frozenset[str]


def parse_agent_output(data: object) -> AgentDecision:
    if not isinstance(data, dict):
        raise BadOutput("output is not an object")
    action = data.get("action")
    if action == "ask":
        return AgentDecision("ask", [], {})
    if action != "recommend":
        raise BadOutput(f"unknown action: {action!r}")
    raw = data.get("picks")
    if not isinstance(raw, list):
        raise BadOutput("picks is not a list")
    picks: list[int] = []
    reasons: dict[int, str] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        dish_id = item.get("id")
        if not isinstance(dish_id, int) or isinstance(dish_id, bool) or dish_id in picks:
            continue
        picks.append(dish_id)
        reason = item.get("reason")
        if isinstance(reason, str):
            reason = reason.strip()
            if reason and len(reason) <= MAX_REASON_CHARS:
                reasons[dish_id] = reason
        if len(picks) == MAX_PICKS:
            break
    return AgentDecision("recommend", picks, reasons)


def _tags(raw: object) -> set[str]:
    out: set[str] = set()
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, str):
            continue
        try:
            out.add(parse_tag(_COLON_SPACES.sub(":", item.strip().lower())))
        except ValueError:
            continue
    return out


def parse_intent_output(data: object) -> Intent | None:
    if not isinstance(data, dict):
        return None
    required = _tags(data.get("required_tags"))
    excluded = _tags(data.get("excluded_tags"))
    preferred = _tags(data.get("preferred_tags"))
    if (required & excluded) or (required & preferred) or (excluded & preferred):
        return None
    if not (required or excluded or preferred):
        return None
    return Intent(frozenset(required), frozenset(excluded), frozenset(preferred))
