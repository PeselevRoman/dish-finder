from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from dish_common.vocabulary import Ingredient
from pydantic import BaseModel, Field, field_validator, model_validator

from app.tags import parse_tag


class SessionCreate(BaseModel):
    required_tags: list[str] = Field(default_factory=list)
    excluded_tags: list[str] = Field(default_factory=list)
    preferred_tags: list[str] = Field(default_factory=list)

    @field_validator("required_tags", "excluded_tags", "preferred_tags")
    @classmethod
    def _parse_tags(cls, values: list[str]) -> list[str]:
        return [parse_tag(v) for v in values]

    @model_validator(mode="after")
    def _no_overlap(self) -> Self:
        both = set(self.required_tags) & set(self.excluded_tags)
        if both:
            raise ValueError(f"tags both required and excluded: {sorted(both)}")
        return self


class SessionOut(BaseModel):
    id: UUID
    required_tags: list[str]
    excluded_tags: list[str]
    preferred_tags: list[str]
    status: str


class SuggestionOut(BaseModel):
    id: int
    name: str
    restaurant_id: int
    restaurant_name: str
    price: float
    description: str | None
    tags: dict[str, list[str]]
    reason: str
    score: float


class QuestionOut(BaseModel):
    tag: str
    text: str
    # True when the agent asked on its own: the user did not press "Ask me a question".
    skippable: bool = False


class SuggestionsOut(BaseModel):
    suggestions: list[SuggestionOut]
    exhausted: bool
    message: str | None = None
    kind: Literal["suggestions", "question", "rephrase"] = "suggestions"
    source: Literal["agent", "fallback"] = "fallback"
    question: QuestionOut | None = None
    learning: Literal["saved", "failed", "none"] = "none"
    # Dishes meeting the session requirements (shown or not) and those requirements.
    matching: int | None = None
    required_tags: list[str] = []


class SuggestionsRequest(BaseModel):
    free_text: str | None = Field(None, max_length=300)
    ask: bool = False

    @field_validator("free_text")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value if value and value.strip() else None


class AnswerRequest(BaseModel):
    tag: str
    answer: Literal["yes", "no", "skip"]

    @field_validator("tag")
    @classmethod
    def _parse_tag(cls, value: str) -> str:
        return parse_tag(value)


class FeedbackRequest(BaseModel):
    dish_id: int
    rating: Literal["up", "down"]


class NeverShowRequest(BaseModel):
    dish_id: int
    scope: Literal["restaurant", "dish", "ingredient"]
    ingredient: str | None = None

    @model_validator(mode="after")
    def _check_ingredient(self) -> Self:
        if self.scope == "ingredient":
            if self.ingredient is None:
                raise ValueError("ingredient is required for scope ingredient")
            if self.ingredient not in {m.value for m in Ingredient}:
                raise ValueError(f"unknown ingredient: {self.ingredient}")
        elif self.ingredient is not None:
            raise ValueError("ingredient is only allowed for scope ingredient")
        return self


class OrderRequest(BaseModel):
    dish_id: int


class OrderOut(BaseModel):
    order_id: int
    dish_id: int


class EventOut(BaseModel):
    id: int
    type: str
    payload: dict
    created_at: datetime


class DebugOut(BaseModel):
    session_id: UUID
    status: str
    required_tags: list[str]
    excluded_tags: list[str]
    preferred_tags: list[str]
    tag_weights: dict[str, float]
    shown_count: int
    asked_tags: list[str]
    pending_question: str | None
    intent_text: str | None
    agent_questions: int
    events: list[EventOut]
