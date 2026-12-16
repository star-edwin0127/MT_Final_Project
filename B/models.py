"""Small, validated contracts for Member B's image recognition boundary."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DishCandidate(BaseModel):
    """A visible ingredient candidate with an optional, unconfirmed weight estimate."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80, description="A short English name for one separately visible ingredient, never a recipe, mixed dish, or cooking label.")
    name_zh: str | None = Field(
        default=None, min_length=1, max_length=80,
        description="Traditional Chinese translation of the same ingredient, preserving specificity; null if unknown. This is an ingredient label, not a guessed food database entry.",
    )
    alternatives: list[str] = Field(default_factory=list, max_length=5, description="Alternative English ingredient names, never recipe or mixed-dish names.")
    visual_notes: str = Field(default="", max_length=300, description="Visible evidence described briefly in English.")
    estimated_grams: float | None = Field(
        default=None,
        strict=True,
        gt=0,
        allow_inf_nan=False,
        description=(
            "Approximate edible mass of this ingredient alone in grams (g), "
            "estimated from the photo, not measured on a scale. Never use a whole "
            "mixed dish's weight for one ingredient. Exclude containers. Use a "
            "rounded positive number or null when this ingredient cannot be weighed visually."
        ),
    )

    @field_validator("alternatives")
    @classmethod
    def clean_alternatives(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            value = value.strip()
            if not value or len(value) > 80:
                raise ValueError("alternative names must contain 1 to 80 characters")
            if value not in cleaned:
                cleaned.append(value)
        return cleaned


class RecognitionResult(BaseModel):
    """Application result. Metadata is set locally, not trusted from the model."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "no_food", "uncertain", "error"]
    dishes: list[DishCandidate] = Field(default_factory=list, max_length=20)
    message: str
    error_code: str | None = None
    retryable: bool = False
    model: str = ""
    provider: str = "gemini"
    requires_confirmation: bool = True


class VisionResponse(BaseModel):
    """The only structured fields requested from the external vision model."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    image_is_food: bool
    can_identify: bool = Field(description="Whether visible ingredients can be separated and their individual portions reasonably estimated for user review.")
    dishes: list[DishCandidate] = Field(max_length=20)
    message: str = Field(max_length=300, description="One short English sentence about ingredient visibility and whether individual weights need review.")
