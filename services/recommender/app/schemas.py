from typing import Self
from uuid import UUID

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


class SuggestionsOut(BaseModel):
    suggestions: list[SuggestionOut]
    exhausted: bool
    message: str | None = None
