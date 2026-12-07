import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

from dish_common.vocabulary import GROUP_ENUMS, Cuisine, Ingredient, TagGroup
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


class HardPrefType(StrEnum):
    banned_restaurant = "banned_restaurant"
    banned_dish = "banned_dish"
    hated_ingredient = "hated_ingredient"


class HardPrefSource(StrEnum):
    onboarding = "onboarding"
    settings = "settings"
    feedback = "feedback"


class PreferableType(StrEnum):
    dish = "dish"
    tag = "tag"
    restaurant = "restaurant"
    favorite_cuisine = "favorite_cuisine"


class CreatablePreferableType(StrEnum):
    """Types accepted by POST /profile/preferables; dish goes through PUT /profile/favorites."""

    tag = "tag"
    restaurant = "restaurant"


Value = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_ID_RE = re.compile(r"[0-9]+")


class HardPrefIn(BaseModel):
    type: HardPrefType
    value: Value
    source: HardPrefSource

    @model_validator(mode="after")
    def _check_value(self) -> Self:
        if self.type is HardPrefType.hated_ingredient:
            if self.value not in {m.value for m in Ingredient}:
                raise ValueError(f"unknown ingredient: {self.value!r}")
        elif not _ID_RE.fullmatch(self.value):
            raise ValueError("value must be an integer id (digits only)")
        return self


class HardPrefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    value: str
    source: str


def validate_tag(value: str) -> str:
    group, sep, tag_value = value.partition(":")
    if not sep or group not in set(TagGroup):
        raise ValueError("tag value must look like 'group:value' with a known group")
    if tag_value not in {m.value for m in GROUP_ENUMS[TagGroup(group)]}:
        raise ValueError(f"invalid value {tag_value!r} for tag group {group!r}")
    return value


class PreferableIn(BaseModel):
    type: CreatablePreferableType
    value: Value
    weight: float = Field(default=1.0, gt=0, le=100, allow_inf_nan=False)

    @model_validator(mode="after")
    def _check_value(self) -> Self:
        if self.type is CreatablePreferableType.restaurant:
            if not _ID_RE.fullmatch(self.value):
                raise ValueError("restaurant value must be an integer id (digits only)")
        else:
            validate_tag(self.value)
        return self


class OrderIn(BaseModel):
    dish_id: int = Field(ge=1)
    restaurant_id: int = Field(ge=1)
    tags: list[Value]

    @field_validator("tags")
    @classmethod
    def _check_tags(cls, tags: list[str]) -> list[str]:
        return [validate_tag(t) for t in dict.fromkeys(tags)]


class NudgeIn(BaseModel):
    tag: Value
    delta: float = Field(allow_inf_nan=False)

    @field_validator("tag")
    @classmethod
    def _check_tag(cls, tag: str) -> str:
        return validate_tag(tag)

    @field_validator("delta")
    @classmethod
    def _check_delta(cls, delta: float) -> float:
        if delta == 0 or abs(delta) > 0.1:
            raise ValueError("delta must be non-zero with absolute value at most 0.1")
        return delta


class NudgesIn(BaseModel):
    tags: list[NudgeIn] = Field(min_length=1, max_length=40)


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dish_id: int
    created_at: datetime


class PreferableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    value: str
    weight: float


class FavoritesIn(BaseModel):
    dish_ids: list[int]


class FavoriteCuisinesIn(BaseModel):
    cuisines: list[Cuisine]

    @field_validator("cuisines")
    @classmethod
    def _dedupe(cls, cuisines: list[Cuisine]) -> list[Cuisine]:
        # The vocabulary has 20 cuisines, so distinct values can never exceed 20.
        return list(dict.fromkeys(cuisines))


class ProfileOut(BaseModel):
    favorites: list[int]
    favorite_cuisines: list[str]
    hard_prefs: list[HardPrefOut]
    preferables: list[PreferableOut]
