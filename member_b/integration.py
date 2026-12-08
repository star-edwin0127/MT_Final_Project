"""Validate user-confirmed food names and prepare the B -> C / D handoff.

This module does not estimate weights, nutrition, or medical advice. Every
exported ingredient must have a reviewed numeric weight and its source.
``build_meal`` is the simple entry point for reviewed food rows. The separate
confirmation and export functions remain available for existing integrations.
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

# Exact single-ingredient aliases only. Unknown ingredient names stay intact.
_INGREDIENT_ALIASES = {
    "Egg": ("eggs", "boiled egg", "boiled eggs", "fried egg", "fried eggs", "scrambled egg", "scrambled eggs"),
    "Chicken": ("grilled chicken", "steamed chicken", "roasted chicken"),
    "Pork": ("grilled pork", "steamed pork"),
    "Beef": ("grilled beef", "steamed beef", "roasted beef"),
    "Fish": ("grilled fish", "steamed fish", "roasted fish"),
    "Tofu": ("grilled tofu", "steamed tofu", "fried tofu"),
    "Rice": ("steamed rice", "boiled rice", "cooked rice"),
    "Brown rice": ("steamed brown rice", "boiled brown rice"),
    "White rice": ("steamed white rice", "boiled white rice"),
    "Chicken breast": ("grilled chicken breast", "steamed chicken breast", "roasted chicken breast"),
    "Chicken thigh": ("grilled chicken thigh", "steamed chicken thigh", "roasted chicken thigh"),
    "Salmon": ("grilled salmon", "steamed salmon", "roasted salmon"),
    "Broccoli": ("steamed broccoli", "boiled broccoli"),
    "Potato": ("potatoes", "boiled potato", "boiled potatoes"),
    "Carrot": ("carrots", "steamed carrot", "steamed carrots"),
    "Tomato": ("tomatoes",),
    "Bread": (),
    "Vegetables": (),
}
# Display/handoff translations only: these are not nutrient catalog selections.
_CHINESE_NAMES = {
    "Egg": "蛋", "Chicken": "雞肉", "Pork": "豬肉", "Beef": "牛肉",
    "Fish": "魚肉", "Tofu": "豆腐", "Rice": "米飯", "Brown rice": "糙米飯",
    "White rice": "白飯", "Chicken breast": "雞胸肉", "Chicken thigh": "雞腿肉",
    "Salmon": "鮭魚", "Broccoli": "青花菜", "Potato": "馬鈴薯",
    "Carrot": "胡蘿蔔", "Tomato": "番茄", "Bread": "麵包", "Vegetables": "蔬菜",
}
_ENGLISH_NAMES = {chinese: english for english, chinese in _CHINESE_NAMES.items()}
_CHINESE_ALIASES = {
    "雞蛋": "蛋", "魚": "魚肉", "紅蘿蔔": "胡蘿蔔", "蕃茄": "番茄",
    "綠花椰菜": "青花菜", "西蘭花": "青花菜",
}
_MIXED_DISH_NAMES = {
    "fried rice", "egg fried rice", "chicken fried rice", "pork fried rice",
    "beef fried rice", "shrimp fried rice", "chicken curry", "curry chicken",
    "curry rice", "chicken rice", "tomato and egg", "tomato and eggs",
    "tomato and egg dish", "salad", "chicken salad", "egg salad",
    "vegetable salad", "fruit salad", "sandwich", "egg sandwich",
    "chicken sandwich", "pizza", "cheese pizza", "pepperoni pizza",
    "炒飯", "蛋炒飯", "雞肉炒飯", "豬肉炒飯", "牛肉炒飯", "蝦仁炒飯",
    "咖哩雞", "雞肉咖哩", "咖哩飯", "雞肉飯", "番茄炒蛋", "蕃茄炒蛋",
    "沙拉", "三明治", "披薩",
}


def normalize_ingredient_name(name: str) -> str:
    """Normalize known ingredient aliases; never split a dish or its weight."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Ingredient name must be non-empty text.")
    cleaned = " ".join(name.split())
    key = " ".join(cleaned.casefold().replace("-", " ").replace("&", " and ").split())
    if key in _MIXED_DISH_NAMES:
        raise ValueError(
            "This is a mixed dish. Use separate ingredient rows with individually confirmed weights."
        )
    for ingredient, aliases in _INGREDIENT_ALIASES.items():
        if key == ingredient.casefold() or key in aliases:
            return ingredient
    return cleaned


def _has_chinese(text: str) -> bool:
    return any("\u3400" <= char <= "\u9fff" for char in text)


def ingredient_labels(
    name: str, *, name_zh: str | None = None, display_name: str | None = None,
) -> dict[str, str]:
    """Return Chinese handoff and English display labels, without catalog guesses.

    Known aliases translate locally. Unknown English names require ``name_zh``;
    unknown Chinese names require ``display_name``. Conflicting known labels
    raise ``ValueError`` so an edited ingredient cannot reuse stale labels.
    """
    name = normalize_ingredient_name(_text(
        name, label="name", row_number=1, limit=MAX_NAME_LENGTH, required=True,
    ))
    chinese = _text(name_zh, label="name_zh", row_number=1, limit=MAX_NAME_LENGTH, required=False)
    english = _text(display_name, label="display_name", row_number=1, limit=MAX_NAME_LENGTH, required=False)
    if chinese is not None:
        chinese = _CHINESE_ALIASES.get(chinese, chinese)
    if _has_chinese(name):
        name = _CHINESE_ALIASES.get(name, name)
        if chinese is not None and chinese != name:
            raise ValueError("The Chinese ingredient labels conflict. Review the edited ingredient.")
        chinese = name
        english = english or _ENGLISH_NAMES.get(chinese)
    else:
        if english is not None and normalize_ingredient_name(english).casefold() != name.casefold():
            raise ValueError("The English ingredient labels conflict. Review the edited ingredient.")
        english = name
        chinese = chinese or _CHINESE_NAMES.get(english)
    if chinese is None or not _has_chinese(chinese):
        raise ValueError("Provide a Traditional Chinese ingredient name in name_zh before confirming.")
    if english is None or _has_chinese(english) or not any(char.isascii() and char.isalpha() for char in english):
        raise ValueError("Provide an English ingredient name in display_name before confirming.")
    chinese = normalize_ingredient_name(chinese)
    english = normalize_ingredient_name(english)
    known_chinese = _CHINESE_NAMES.get(english)
    known_english = _ENGLISH_NAMES.get(chinese)
    if (known_chinese is not None and known_chinese != chinese) or (known_english is not None and known_english != english):
        raise ValueError("The English and Chinese ingredient labels conflict. Review both names before confirming.")
    return {"name": chinese, "display_name": english}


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
            raise ValueError(f"Food {row_number}: enter a food name.")
        return None
    if not isinstance(value, str):
        raise ValueError(f"Food {row_number}: {label} must be text.")
    # Collapse pasted line breaks/tabs into readable spaces, while rejecting
    # non-printing controls that could make the confirmed/exported name differ.
    normalized = " ".join(value.split())
    if any(unicodedata.category(char) in {"Cc", "Cf"} for char in normalized):
        raise ValueError(f"Food {row_number}: {label} contains unsupported control characters.")
    if len(normalized) > limit:
        raise ValueError(f"Food {row_number}: {label} must be at most {limit} characters.")
    return normalized


def _grams(value: object, *, row_number: int) -> int | float:
    if _is_blank(value):
        raise ValueError(f"Food {row_number}: enter a weight in grams before confirming.")
    message = f"Food {row_number}: grams must be a positive, finite number."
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
    message = "Total grams exceeds the supported finite numeric range. Check each food's weight."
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

    ``name`` and positive finite numeric ``grams`` are required. English names
    use a known local translation or explicit ``name_zh``; Chinese names use
    a known translation or explicit English ``display_name``. An optional
    human-selected ``database_name`` is preserved exactly, never inferred.
    ``portion``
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
        raise ValueError("source must be 'manual' or 'ai_confirmed'.")
    if not isinstance(rows, list):
        raise ValueError("Food data must be a list.")

    confirmed: list[dict] = []
    for row_number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Food {row_number}: each row must be a dictionary.")
        if all(
            _is_blank(value) for key, value in row.items()
            if key not in {"source", "weight_source"}
        ):
            continue
        name = _text(
            row.get("name"), label="name", row_number=row_number,
            limit=MAX_NAME_LENGTH, required=True,
        )
        labels = ingredient_labels(name, name_zh=row.get("name_zh"), display_name=row.get("display_name"))
        database_name = row.get("database_name")
        if _is_blank(database_name):
            database_name = None
        elif (
            not isinstance(database_name, str) or len(database_name) > MAX_NAME_LENGTH
            or not _has_chinese(database_name)
            or any(unicodedata.category(char) in {"Cc", "Cf"} for char in database_name)
        ):
            raise ValueError(f"Food {row_number}: database_name must be an exact Chinese catalog name.")
        portion = _text(
            row.get("portion"), label="portion", row_number=row_number,
            limit=MAX_PORTION_LENGTH, required=False,
        )
        grams = _grams(row.get("grams"), row_number=row_number)
        weight_source = row.get("weight_source", "user_entered")
        if not isinstance(weight_source, str) or weight_source not in ALLOWED_WEIGHT_SOURCES:
            raise ValueError(
                f"Food {row_number}: weight_source must be 'ai_estimate' or 'user_entered'."
            )

        dish = {
            **labels,
            "grams": grams,
            "weight_source": weight_source,
            "source": source,
            "confirmed": True,
        }
        if database_name is not None:
            dish["database_name"] = database_name
        if portion is not None:
            label = f"{grams} g"
            # The numeric grams field already preserves the exact value. Do
            # not duplicate an oversized integer as an unusable text label.
            if len(label) <= MAX_PORTION_LENGTH:
                dish["portion"] = label
        confirmed.append(dish)

    if not confirmed:
        raise ValueError("Enter at least one food with a name and weight.")
    # Reject overflowing totals while the UI is still handling confirmation
    # errors, rather than allowing a later download step to fail unexpectedly.
    _total_grams(confirmed)
    return confirmed


def _verified_dishes(confirmed_dishes: list[dict]) -> list[dict]:
    if not isinstance(confirmed_dishes, list) or not confirmed_dishes:
        raise ValueError("Confirm at least one food before exporting.")
    sources = []
    for row_number, row in enumerate(confirmed_dishes, start=1):
        if not isinstance(row, dict) or row.get("confirmed") is not True:
            raise ValueError(f"Food {row_number} has not been confirmed by the user.")
        source = row.get("source", "manual")
        if not isinstance(source, str) or source not in ALLOWED_SOURCES:
            raise ValueError(f"Food {row_number}: source must be 'manual' or 'ai_confirmed'.")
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
            "display_name": row["display_name"],
            "grams": row["grams"],
            "weight_source": row["weight_source"],
        }
        if "portion" in row:
            dish["portion"] = row["portion"]
        if "database_name" in row:
            dish["database_name"] = row["database_name"]
        dishes.append(dish)
    return {
        "dishes": dishes,
        "total_grams": _total_grams(dishes),
        "unit": "g",
        "source": "member_b",
        "confirmed": True,
    }


def to_nutrition_input(confirmed_dishes: list[dict]) -> list[dict]:
    """Return bilingual ingredient/weight rows without importing or calling C."""
    return [
        {key: row[key] for key in ("name", "display_name", "grams", "weight_source", "database_name") if key in row}
        for row in _verified_dishes(confirmed_dishes)
    ]


def build_meal(foods: list[dict], *, source: str = "manual") -> dict:
    """Return the final meal dictionary from food rows the user has reviewed.

    Each row needs ``name`` and numeric ``grams``, plus a translation for names
    outside the local bilingual table. Final ``name`` is Chinese and
    ``display_name`` is English. Keep ``weight_source`` as
    ``ai_estimate`` when using an AI weight; the default is ``user_entered``.
    Call after the user approves the names and weights. Invalid or incomplete
    rows raise ``ValueError`` with an English message.
    """
    return to_dietary_meal_data(confirm_dishes(foods, source=source))
