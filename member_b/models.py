"""Small, validated contracts for Member B's image recognition boundary."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DishCandidate(BaseModel):
    """A visible food candidate with an optional, unconfirmed photo weight estimate."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80, description="A short English name for the visible food.")
    alternatives: list[str] = Field(default_factory=list, max_length=5, description="Alternative English food names when identification is uncertain.")
    visual_notes: str = Field(default="", max_length=300, description="Visible evidence described briefly in English.")
    estimated_grams: float | None = Field(
        default=None,
        strict=True,
        gt=0,
        allow_inf_nan=False,
        description=(
            "Approximate edible food mass in grams (g), estimated from the photo; "
            "not a scale measurement. Exclude containers. Use a sensible rounded "
            "positive number, or null if the visible portion cannot be estimated."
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
    can_identify: bool
    dishes: list[DishCandidate] = Field(max_length=20)
    message: str = Field(max_length=300, description="One short English sentence about photo clarity.")
