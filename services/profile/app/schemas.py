from enum import StrEnum
from typing import Self

from dish_common.vocabulary import GROUP_ENUMS, Ingredient, TagGroup
from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class HardPrefIn(BaseModel):
    type: HardPrefType
    value: str = Field(min_length=1)
    source: HardPrefSource

    @model_validator(mode="after")
    def _check_value(self) -> Self:
        if self.type is HardPrefType.hated_ingredient and self.value not in {
            m.value for m in Ingredient
        }:
            raise ValueError(f"unknown ingredient: {self.value!r}")
        return self


class HardPrefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    value: str
    source: str


class PreferableIn(BaseModel):
    type: PreferableType
    value: str = Field(min_length=1)
    weight: float = 1.0

    @model_validator(mode="after")
    def _check_value(self) -> Self:
        if self.type is PreferableType.tag:
            group, sep, value = self.value.partition(":")
            if not sep or group not in set(TagGroup):
                raise ValueError("tag value must look like 'group:value' with a known group")
            if value not in {m.value for m in GROUP_ENUMS[TagGroup(group)]}:
                raise ValueError(f"invalid value {value!r} for tag group {group!r}")
        return self


class PreferableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    value: str
    weight: float


class FavoritesIn(BaseModel):
    dish_ids: list[int]


class ProfileOut(BaseModel):
    favorites: list[int]
    hard_prefs: list[HardPrefOut]
    preferables: list[PreferableOut]
