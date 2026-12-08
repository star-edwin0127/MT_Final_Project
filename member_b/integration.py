"""Validate user-confirmed food names and prepare the B -> C / D handoff.

This module does not estimate weights, nutrition, or medical advice. Every
exported dish must have a reviewed numeric weight and its source. Call
``confirm_dishes`` only after the user has reviewed the editable food list;
both export functions require that confirmation marker.
"""

from __future__ import annotations

import math
from decimal import Decimal, DecimalException, localcontext
from numbers import Integral, Real
import unicodedata


MAX_NAME_LENGTH = 120
MAX_PORTION_LENGTH = 160
ALLOWED_SOURCES = frozenset({"manual", "ai_confirmed"})
ALLOWED_WEIGHT_SOURCES = frozenset({"ai_estimate", "user_entered"})


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _text(
    value: object,
    *,
    label: str,
    row_number: int,
    limit: int,
    required: bool,
) -> str | None:
    if _is_blank(value):
        if required:
            raise ValueError(f"第 {row_number} 道菜需要填寫菜名。")
        return None
    if not isinstance(value, str):
        raise ValueError(f"第 {row_number} 道菜的{label}必須是文字。")
    # Collapse pasted line breaks/tabs into readable spaces, while rejecting
    # non-printing controls that could make the confirmed/exported name differ.
    normalized = " ".join(value.split())
    if any(unicodedata.category(char) in {"Cc", "Cf"} for char in normalized):
        raise ValueError(f"第 {row_number} 道菜的{label}含有無法顯示的字元。")
    if len(normalized) > limit:
        raise ValueError(f"第 {row_number} 道菜的{label}不能超過 {limit} 個字元。")
    return normalized


def _grams(value: object, *, row_number: int) -> int | float:
    if _is_blank(value):
        raise ValueError(f"第 {row_number} 道菜尚未填寫公克數，請補上重量後再確認。")
    message = f"第 {row_number} 道菜的公克數必須是大於 0 的有限數字。"
    # bool is a Python integer subclass, but is never a user-provided weight.
    # Numeric strings must be parsed by the UI so text such as '150kg' cannot
    # accidentally be treated as grams at this integration boundary.
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(message)
    if isinstance(value, Integral):
        number = int(value)
        if number <= 0:
            raise ValueError(message)
        return number
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(message) from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(message)
    # Keep scientific notation for very large/small floats; expanding 1e308
    # into a hundreds-digit integer would create an unreadable portion label.
    return int(number) if str(number).endswith(".0") else number


def _total_grams(dishes: list[dict]) -> int | float:
    """Add decimal representations exactly, then return a finite JSON number."""
    message = "總公克數超過可輸出的有限數值範圍，請檢查各道菜的重量。"
    try:
        values = [Decimal(str(dish["grams"])) for dish in dishes]
        # Cover both the largest integer part and the smallest decimal place.
        # This also keeps integer sums exact beyond Decimal's default precision.
        precision = (
            max(value.adjusted() for value in values)
            - min(value.as_tuple().exponent for value in values)
            + len(str(len(values))) + 2
        )
        with localcontext() as context:
            context.prec = max(28, precision)
            total = sum(values, Decimal(0))
        numeric_total = float(total)
        if not total.is_finite() or not math.isfinite(numeric_total) or numeric_total <= 0:
            raise ValueError(message)
        # Integer-only meals retain exact integer sums. When an input uses
        # scientific/decimal notation, keep the resulting finite JSON float.
        if all(isinstance(dish["grams"], Integral) for dish in dishes):
            return int(total)
        return numeric_total
    except (ValueError, TypeError, OverflowError, DecimalException) as exc:
        raise ValueError(message) from exc


def confirm_dishes(rows: list[dict], *, source: str = "manual") -> list[dict]:
    """Validate an explicitly reviewed editor list without changing the input.

    ``name`` and positive finite numeric ``grams`` are required; ``portion``
    is optional human text. Missing weights are never replaced with zero.
    ``weight_source`` is either ``ai_estimate`` or ``user_entered`` (default).
    Completely blank editor rows are ignored, but partly filled rows need
    both a name and weight before they can be confirmed.

    Explicit grams are authoritative.  When a portion label is also supplied,
    it is replaced with the same gram value (for example ``"150 g"``), avoiding
    contradictory weights in the data handed to other members.  The UI may
    retain its original editor text separately for later editing.
    """
    if not isinstance(source, str) or source not in ALLOWED_SOURCES:
        raise ValueError("source 必須是 manual 或 ai_confirmed。")
    if not isinstance(rows, list):
        raise ValueError("菜色資料必須是清單。")

    confirmed: list[dict] = []
    for row_number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"第 {row_number} 道菜的資料必須是物件。")
        if all(
            _is_blank(value) for key, value in row.items()
            if key not in {"source", "weight_source"}
        ):
            continue
        name = _text(
            row.get("name"), label="菜名", row_number=row_number,
            limit=MAX_NAME_LENGTH, required=True,
        )
        portion = _text(
            row.get("portion"), label="份量", row_number=row_number,
            limit=MAX_PORTION_LENGTH, required=False,
        )
        grams = _grams(row.get("grams"), row_number=row_number)
        weight_source = row.get("weight_source", "user_entered")
        if not isinstance(weight_source, str) or weight_source not in ALLOWED_WEIGHT_SOURCES:
            raise ValueError(
                f"第 {row_number} 道菜的 weight_source 必須是 ai_estimate 或 user_entered。"
            )

        dish = {
            "name": name,
            "grams": grams,
            "weight_source": weight_source,
            "source": source,
            "confirmed": True,
        }
        if portion is not None:
            label = f"{grams} g"
            # The numeric grams field already preserves the exact value. Do
            # not duplicate an oversized integer as an unusable text label.
            if len(label) <= MAX_PORTION_LENGTH:
                dish["portion"] = label
        confirmed.append(dish)

    if not confirmed:
        raise ValueError("請至少確認一道有菜名的餐點。")
    # Reject overflowing totals while the UI is still handling confirmation
    # errors, rather than allowing a later download step to fail unexpectedly.
    _total_grams(confirmed)
    return confirmed


def _verified_dishes(confirmed_dishes: list[dict]) -> list[dict]:
    if not isinstance(confirmed_dishes, list) or not confirmed_dishes:
        raise ValueError("請先確認至少一道菜色，再匯出資料。")
    sources = []
    for row_number, row in enumerate(confirmed_dishes, start=1):
        if not isinstance(row, dict) or row.get("confirmed") is not True:
            raise ValueError(f"第 {row_number} 道菜尚未經過使用者確認。")
        source = row.get("source", "manual")
        if not isinstance(source, str) or source not in ALLOWED_SOURCES:
            raise ValueError(f"第 {row_number} 道菜的 source 必須是 manual 或 ai_confirmed。")
        sources.append(source)
    # Revalidate even previously confirmed data: callers can edit mutable dicts
    # after confirmation. Preserve per-dish provenance while doing so.
    verified = confirm_dishes(confirmed_dishes)
    for dish, source in zip(verified, sources):
        dish["source"] = source
    return verified


def to_dietary_meal_data(confirmed_dishes: list[dict]) -> dict:
    """Return D's ``evaluate_meal(..., meal_data)`` input, without nutrients."""
    dishes = []
    for row in _verified_dishes(confirmed_dishes):
        dish = {
            "name": row["name"],
            "grams": row["grams"],
            "weight_source": row["weight_source"],
        }
        if "portion" in row:
            dish["portion"] = row["portion"]
        dishes.append(dish)
    return {
        "dishes": dishes,
        "total_grams": _total_grams(dishes),
        "unit": "g",
        "source": "member_b",
        "confirmed": True,
    }


def to_nutrition_input(confirmed_dishes: list[dict]) -> list[dict]:
    """Return C's documented name/grams pairs, without importing or calling C."""
    return [
        {"name": row["name"], "grams": row["grams"]}
        for row in _verified_dishes(confirmed_dishes)
    ]
