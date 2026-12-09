"""Value types going into and out of the agent graph."""

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from app.agent.question import Question
from app.domain import Candidate, Context
from app.index import CatalogIndex


@dataclass(frozen=True)
class SessionState:
    """The session as the graph sees it; the route loads it from and stores it to the DB."""

    required: frozenset[str]
    excluded: frozenset[str]
    preferred: frozenset[str]
    want_vec: np.ndarray | None
    shown: tuple[int, ...]
    tag_weights: Mapping[str, float]
    asked_tags: tuple[str, ...]
    agent_questions: int
    pending_question: str | None
    intent_text: str | None


@dataclass(frozen=True)
class AgentRequest:
    free_text: str | None = None
    ask: bool = False
    allow_question: bool = True  # False: the agent may not answer with a question


@dataclass(frozen=True)
class AgentResult:
    kind: str  # "suggestions" | "question" | "rephrase"
    source: str  # "agent" | "fallback"
    picks: tuple[Candidate, ...]
    reasons: Mapping[int, str]
    question: Question | None
    exhausted: bool
    message: str | None
    state: SessionState
    ctx: Context
    index: CatalogIndex
    agent_asked: bool = False  # a question the agent chose to ask, not the user
    # The model's own reasons for the shown picks, before the grounding guard replaced some.
    raw_reasons: Mapping[int, str] = field(default_factory=dict)
    matching: int | None = None  # dishes meeting the requirements, shown or not
