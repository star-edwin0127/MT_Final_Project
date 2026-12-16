"""Confirmation/export boundaries and an optional real member-D smoke test."""

from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys

import pytest

from member_b.integration import (
    MAX_NAME_LENGTH,
    MAX_PORTION_LENGTH,
    build_meal,
    confirm_dishes,
    ingredient_labels,
    normalize_ingredient_name,
    to_dietary_meal_data,
    to_nutrition_input,
)


def test_confirm_normalizes_editor_data_without_mutating_it():
    rows = [
        {"name": "  Steamed\n chicken  ", "portion": "  half a bowl  ", "grams": 120,
         "weight_source": "ai_estimate", "model_confidence": 0.99},
        {"name": "Rice", "portion": "", "grams": 150},
        {"name": " ", "portion": None, "grams": None, "weight_source": "user_entered"},
        {},
    ]
    original = copy.deepcopy(rows)
    assert confirm_dishes(rows, source="ai_confirmed") == [
        {"name": "雞肉", "display_name": "Chicken", "portion": "120 g", "grams": 120,
         "weight_source": "ai_estimate", "source": "ai_confirmed", "confirmed": True},
        {"name": "米飯", "display_name": "Rice", "grams": 150, "weight_source": "user_entered",
         "source": "ai_confirmed", "confirmed": True},
    ]
    assert rows == original


@pytest.mark.parametrize(("name", "expected"), [
    ("egg", "Egg"),
    ("EGGS", "Egg"),
    ("  boiled eggs  ", "Egg"),
    ("Fried eggs", "Egg"),
    ("Scrambled eggs", "Egg"),
    ("Grilled chicken", "Chicken"),
    ("Steamed chicken", "Chicken"),
    ("Roasted chicken", "Chicken"),
    ("Grilled pork", "Pork"),
    ("Steamed pork", "Pork"),
    ("Grilled beef", "Beef"),
    ("Steamed fish", "Fish"),
    ("Fried tofu", "Tofu"),
    ("steamed BROWN RICE", "Brown rice"),
    ("Grilled chicken breast", "Chicken breast"),
    ("grilled SALMON", "Salmon"),
])
def test_explicit_single_ingredient_aliases_keep_specificity(name, expected):
    assert normalize_ingredient_name(name) == expected


@pytest.mark.parametrize("name", [
    "Bok choy", "Black-eyed peas", "Salad greens", "Sandwich bread",
    "Curry leaves", "Roasted mystery root", "Eggplant",
])
def test_unknown_ingredient_names_are_not_guessed_or_stripped(name):
    assert normalize_ingredient_name(name) == name


@pytest.mark.parametrize("name,kwargs,chinese,english", [
    ("Egg", {}, "蛋", "Egg"),
    ("Scrambled eggs", {"name_zh": "雞蛋"}, "蛋", "Egg"),
    ("雞蛋", {}, "蛋", "Egg"),
    ("蛋", {"display_name": "boiled eggs"}, "蛋", "Egg"),
    ("Grilled chicken breast", {}, "雞胸肉", "Chicken breast"),
    ("Brown rice", {}, "糙米飯", "Brown rice"),
    ("Fish", {"name_zh": "魚"}, "魚肉", "Fish"),
    ("紅蘿蔔", {"display_name": "Carrot"}, "胡蘿蔔", "Carrot"),
    ("Amaranth seeds", {"name_zh": "莧籽"}, "莧籽", "Amaranth seeds"),
    ("生糙米", {"display_name": "Raw brown rice"}, "生糙米", "Raw brown rice"),
])
def test_bilingual_labels_are_idempotent_and_preserve_specificity(name, kwargs, chinese, english):
    labels = ingredient_labels(name, **kwargs)
    assert labels == {"name": chinese, "display_name": english}
    assert ingredient_labels(**labels) == labels


@pytest.mark.parametrize("name,kwargs", [
    ("Amaranth seeds", {}),
    ("Amaranth seeds", {"name_zh": "Amaranth seeds"}),
    ("莧籽", {}),
    ("莧籽", {"display_name": "莧籽"}),
])
def test_unknown_labels_require_an_explicit_real_translation(name, kwargs):
    with pytest.raises(ValueError) as error:
        ingredient_labels(name, **kwargs)
    assert str(error.value).isascii()


@pytest.mark.parametrize("name,kwargs", [
    ("Egg", {"name_zh": "豬肉"}),
    ("蛋", {"display_name": "Pork"}),
    ("Chicken", {"display_name": "Egg", "name_zh": "雞肉"}),
    ("Amaranth seeds", {"name_zh": "蛋"}),
    ("莧籽", {"display_name": "Egg"}),
])
def test_conflicting_known_labels_are_not_silently_reused(name, kwargs):
    with pytest.raises(ValueError, match="conflict"):
        ingredient_labels(name, **kwargs)


def test_bilingual_export_preserves_only_explicit_catalog_selection_without_mutation():
    foods = [
        {"name": "Egg", "grams": 60, "database_name": "雞蛋(全蛋)", "weight_source": "ai_estimate"},
        {"name": "莧籽", "display_name": "Amaranth seeds", "grams": 20},
    ]
    original = copy.deepcopy(foods)
    confirmed = confirm_dishes(foods, source="ai_confirmed")
    before_export = copy.deepcopy(confirmed)
    meal = to_dietary_meal_data(confirmed)
    assert meal["dishes"] == [
        {"name": "蛋", "display_name": "Egg", "grams": 60,
         "weight_source": "ai_estimate", "database_name": "雞蛋(全蛋)"},
        {"name": "莧籽", "display_name": "Amaranth seeds", "grams": 20, "weight_source": "user_entered"},
    ]
    assert to_nutrition_input(confirmed) == meal["dishes"]
    assert build_meal(meal["dishes"], source="ai_confirmed") == meal
    assert meal["total_grams"] == 80
    assert foods == original and confirmed == before_export


@pytest.mark.parametrize("database_name", [False, 123, [], "Egg", "蛋\x00", "蛋" * (MAX_NAME_LENGTH + 1)])
def test_database_name_must_be_explicit_chinese_text(database_name):
    with pytest.raises(ValueError, match="database_name"):
        build_meal([{"name": "Egg", "grams": 60, "database_name": database_name}])


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_stale_display_name_is_rechecked_before_export(adapter):
    confirmed = confirm_dishes([{"name": "Egg", "grams": 60}])
    confirmed[0]["display_name"] = "Pork"
    with pytest.raises(ValueError, match="conflict"):
        adapter(confirmed)


@pytest.mark.parametrize("name", ["蛋炒飯", "咖哩雞", "沙拉"])
def test_chinese_mixed_dish_cannot_bypass_ingredient_guard(name):
    with pytest.raises(ValueError, match="mixed dish"):
        build_meal([{"name": name, "display_name": "Mixed meal", "grams": 300}])


@pytest.mark.parametrize("name", [
    "Egg fried rice", "Chicken fried rice", "Chicken curry", "Chicken rice",
    "tomato-and-egg dish", "Tomato & eggs", "Salad", "Sandwich", "Pizza",
])
def test_mixed_dishes_require_separate_ingredients_and_confirmed_weights(name):
    with pytest.raises(ValueError, match="separate ingredient rows.*individually confirmed weights"):
        build_meal([{"name": name, "grams": 300}])


def test_ingredient_normalization_preserves_grams_total_and_provenance():
    foods = [
        {"name": "Fried eggs", "grams": 60, "weight_source": "ai_estimate"},
        {"name": "Grilled pork", "grams": 100},
        {"name": "Roasted chicken", "grams": 200, "weight_source": "ai_estimate"},
    ]
    original = copy.deepcopy(foods)
    confirmed = confirm_dishes(foods, source="ai_confirmed")
    meal = to_dietary_meal_data(confirmed)
    assert meal["dishes"] == [
        {"name": "蛋", "display_name": "Egg", "grams": 60, "weight_source": "ai_estimate"},
        {"name": "豬肉", "display_name": "Pork", "grams": 100, "weight_source": "user_entered"},
        {"name": "雞肉", "display_name": "Chicken", "grams": 200, "weight_source": "ai_estimate"},
    ]
    assert meal["total_grams"] == 360
    assert to_nutrition_input(confirmed) == meal["dishes"]
    assert foods == original


def test_mixed_dish_does_not_produce_a_partial_meal_or_guessed_weight_split():
    foods = [{"name": "Egg", "grams": 60}, {"name": "Chicken fried rice", "grams": 300}]
    original = copy.deepcopy(foods)
    with pytest.raises(ValueError, match="mixed dish"):
        build_meal(foods)
    assert foods == original


@pytest.mark.parametrize("rows", [None, {}, "Rice", (), ["Rice"], [None]])
def test_non_list_or_non_dict_rows_are_rejected(rows):
    with pytest.raises(ValueError):
        confirm_dishes(rows)


@pytest.mark.parametrize("rows", [[], [{}], [{"name": " "}], [{"name": None, "grams": None}]])
def test_empty_meal_cannot_be_confirmed(rows):
    with pytest.raises(ValueError):
        confirm_dishes(rows)


@pytest.mark.parametrize("source", ["ai", "ai_assisted", "", None, 1])
def test_unknown_source_is_rejected(source):
    with pytest.raises(ValueError, match="source"):
        confirm_dishes([{"name": "Rice", "grams": 150}], source=source)


@pytest.mark.parametrize("weight_source", ["manual", "ai", "", None, True, {}])
def test_unknown_weight_source_is_rejected(weight_source):
    with pytest.raises(ValueError, match="weight_source"):
        confirm_dishes([{"name": "Rice", "grams": 150, "weight_source": weight_source}])


@pytest.mark.parametrize("name", [None, "", " ", 123, True, [], "x" * (MAX_NAME_LENGTH + 1), "Ri\x00ce", "\u200b"])
def test_invalid_filled_food_names_are_rejected(name):
    with pytest.raises(ValueError):
        confirm_dishes([{"name": name, "portion": "half a bowl", "grams": 150}])


@pytest.mark.parametrize("portion", [123, True, [], "b" * (MAX_PORTION_LENGTH + 1), "half\x00bowl"])
def test_invalid_portion_text_is_rejected(portion):
    with pytest.raises(ValueError):
        confirm_dishes([{"name": "Rice", "portion": portion, "grams": 150}])


@pytest.mark.parametrize("grams", [True, False, 0, -1, float("nan"), float("inf"), -float("inf"), "150", "150kg", [], {}])
def test_non_positive_non_finite_or_non_numeric_grams_are_rejected(grams):
    with pytest.raises(ValueError, match="grams"):
        confirm_dishes([{"name": "Rice", "grams": grams}])


def test_filled_row_without_a_name_is_not_silently_dropped():
    with pytest.raises(ValueError):
        confirm_dishes([{"name": "Vegetables", "grams": 80}, {"name": "", "grams": 100}])
    with pytest.raises(ValueError):
        confirm_dishes([{"name": "Vegetables", "grams": 80}, {"note": "This row has content but no name"}])


@pytest.mark.parametrize("row", [
    {"name": "Rice"},
    {"name": "Rice", "grams": None},
    {"name": "Rice", "grams": ""},
    {"name": "Rice", "grams": " "},
    {"name": "Rice", "portion": "half a bowl"},
])
def test_every_named_row_needs_a_numeric_weight(row):
    with pytest.raises(ValueError, match="grams"):
        confirm_dishes([{"name": "Vegetables", "grams": 80}, row])


def test_explicit_weight_is_authoritative_and_consistent_in_both_exports():
    confirmed = confirm_dishes([
        {"name": "Rice", "grams": 150.0, "portion": "300g"},
        {"name": "Vegetables", "grams": 85.5},
    ])
    assert confirmed[0]["portion"] == "150 g"
    assert confirmed[0]["grams"] == 150
    assert to_dietary_meal_data(confirmed) == {
        "dishes": [
            {"name": "米飯", "display_name": "Rice", "grams": 150, "weight_source": "user_entered", "portion": "150 g"},
            {"name": "蔬菜", "display_name": "Vegetables", "grams": 85.5, "weight_source": "user_entered"},
        ],
        "total_grams": 235.5,
        "unit": "g",
        "source": "member_b",
        "confirmed": True,
    }
    assert to_nutrition_input(confirmed) == [
        {"name": "米飯", "display_name": "Rice", "grams": 150, "weight_source": "user_entered"},
        {"name": "蔬菜", "display_name": "Vegetables", "grams": 85.5, "weight_source": "user_entered"},
    ]


def test_requested_egg_pork_chicken_example_totals_360_grams():
    confirmed = confirm_dishes([
        {"name": "Egg", "grams": 60, "weight_source": "ai_estimate"},
        {"name": "Pork", "grams": 100},
        {"name": "Chicken", "grams": 200, "weight_source": "ai_estimate"},
    ], source="ai_confirmed")
    meal = to_dietary_meal_data(confirmed)
    assert meal == {
        "dishes": [
            {"name": "蛋", "display_name": "Egg", "grams": 60, "weight_source": "ai_estimate"},
            {"name": "豬肉", "display_name": "Pork", "grams": 100, "weight_source": "user_entered"},
            {"name": "雞肉", "display_name": "Chicken", "grams": 200, "weight_source": "ai_estimate"},
        ],
        "total_grams": 360,
        "unit": "g",
        "source": "member_b",
        "confirmed": True,
    }
    assert to_nutrition_input(confirmed) == meal["dishes"]
    # An exported payload must be usable by strict JSON clients (NaN is not JSON).
    assert json.loads(json.dumps(meal, allow_nan=False)) == meal


def test_build_meal_is_the_simple_equivalent_of_the_existing_api():
    foods = [
        {"name": "Egg", "grams": 60, "weight_source": "ai_estimate"},
        {"name": "Pork", "grams": 100},
        {"name": "Chicken", "grams": 200, "weight_source": "ai_estimate"},
    ]
    original = copy.deepcopy(foods)
    meal = build_meal(foods, source="ai_confirmed")
    assert meal == to_dietary_meal_data(confirm_dishes(foods, source="ai_confirmed"))
    assert meal["total_grams"] == 360
    assert meal["dishes"][0]["weight_source"] == "ai_estimate"
    assert meal["dishes"][1]["weight_source"] == "user_entered"
    assert foods == original


def test_build_meal_defaults_to_user_entered_weights():
    assert build_meal([{"name": "Egg", "grams": 60}]) == {
        "dishes": [{"name": "蛋", "display_name": "Egg", "grams": 60, "weight_source": "user_entered"}],
        "total_grams": 60,
        "unit": "g",
        "source": "member_b",
        "confirmed": True,
    }


@pytest.mark.parametrize("foods", [
    [{"name": "Egg"}],
    [{"name": "Egg", "grams": 0}],
    [{"name": "Egg", "grams": 60, "weight_source": "unknown"}],
    [],
])
def test_build_meal_rejects_incomplete_foods_with_an_english_message(foods):
    with pytest.raises(ValueError) as error:
        build_meal(foods)
    assert str(error.value).isascii()


def test_user_food_names_are_preserved_as_data_while_errors_are_english():
    meal = build_meal([{"name": "白飯", "grams": 150}])
    assert meal["dishes"][0]["name"] == "白飯"
    assert meal["dishes"][0]["display_name"] == "White rice"
    with pytest.raises(ValueError, match="grams") as error:
        build_meal([{"name": "白飯"}])
    assert str(error.value).isascii()


def test_unrequested_nutrition_and_model_fields_are_not_exported():
    confirmed = confirm_dishes([
        {"name": "Rice", "grams": 150, "calories": 999, "sodium": 50, "confidence": 0.99},
    ])
    meal = to_dietary_meal_data(confirmed)
    assert meal["dishes"] == [{"name": "米飯", "display_name": "Rice", "grams": 150, "weight_source": "user_entered"}]
    assert not any(key.startswith("total_") and key != "total_grams" for key in meal)


@pytest.mark.parametrize(("weights", "expected"), [
    ([0.1, 0.2], 0.3),
    ([0.1, 0.2, 0.3], 0.6),
    ([0.1, 0.9], 1),
    ([12.25, 95.5], 107.75),
    ([10**29, 1], 10**29 + 1),
])
def test_totals_use_decimal_arithmetic_without_binary_float_artifacts(weights, expected):
    confirmed = confirm_dishes([
        {"name": f"Food {index}", "name_zh": f"食材{index}", "grams": grams}
        for index, grams in enumerate(weights, start=1)
    ])
    meal = to_dietary_meal_data(confirmed)
    assert meal["total_grams"] == expected
    assert json.loads(json.dumps(meal, allow_nan=False))["total_grams"] == expected


@pytest.mark.parametrize("weights", [[1e308, 1e308], [10**400]])
def test_overflowing_total_is_rejected_during_confirmation(weights):
    with pytest.raises(ValueError, match="Total grams"):
        confirm_dishes([{"name": f"Food {index}", "name_zh": f"食材{index}", "grams": grams} for index, grams in enumerate(weights)])


@pytest.mark.parametrize("grams", [1e308, 10**300, 5e-324])
def test_finite_numeric_weights_do_not_create_unexportable_portion_labels(grams):
    confirmed = confirm_dishes([{"name": "Rice", "grams": grams, "portion": "1 bowl"}])
    meal = to_dietary_meal_data(confirmed)
    nutrition = to_nutrition_input(confirmed)
    assert meal["dishes"][0]["grams"] == grams
    assert meal["total_grams"] == grams
    assert nutrition[0]["grams"] == grams
    assert len(meal["dishes"][0].get("portion", "")) <= MAX_PORTION_LENGTH
    json.dumps(meal, allow_nan=False)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
@pytest.mark.parametrize("marker", [None, False, 1, "true", "True"])
def test_exports_require_exact_confirmation_true(adapter, marker):
    with pytest.raises(ValueError, match="confirmed"):
        adapter([{"name": "Rice", "grams": 150, "confirmed": marker}])


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_one_unconfirmed_row_blocks_the_entire_export(adapter):
    rows = confirm_dishes([{"name": "Rice", "grams": 150}]) + [{"name": "Vegetables", "grams": 80}]
    with pytest.raises(ValueError, match="confirmed"):
        adapter(rows)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
@pytest.mark.parametrize("rows", [[], {}, None, ["Rice"]])
def test_export_rejects_invalid_or_empty_container(adapter, rows):
    with pytest.raises(ValueError):
        adapter(rows)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_export_revalidates_a_dict_changed_after_confirmation(adapter):
    confirmed = confirm_dishes([{"name": "Rice", "grams": 150}])
    confirmed[0]["grams"] = float("nan")
    with pytest.raises(ValueError, match="grams"):
        adapter(confirmed)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_export_rejects_missing_weight_even_with_a_confirmation_marker(adapter):
    with pytest.raises(ValueError, match="grams"):
        adapter([{"name": "Rice", "confirmed": True}])


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_export_rejects_invalid_weight_source_after_confirmation(adapter):
    confirmed = confirm_dishes([{"name": "Rice", "grams": 150}])
    confirmed[0]["weight_source"] = "unknown"
    with pytest.raises(ValueError, match="weight_source"):
        adapter(confirmed)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_export_rechecks_total_after_confirmed_weights_change(adapter):
    confirmed = confirm_dishes([{"name": "Rice", "grams": 150}, {"name": "Vegetables", "grams": 80}])
    for dish in confirmed:
        dish["grams"] = 1e308
    with pytest.raises(ValueError, match="Total grams"):
        adapter(confirmed)


def test_exports_are_independent_copies_and_preserve_confirmed_rows():
    confirmed = confirm_dishes([
        {"name": "Rice", "grams": 150, "weight_source": "ai_estimate"},
    ], source="ai_confirmed")
    original = copy.deepcopy(confirmed)
    meal = to_dietary_meal_data(confirmed)
    assert meal["dishes"][0]["weight_source"] == "ai_estimate"
    nutrition = to_nutrition_input(confirmed)
    meal["dishes"][0]["name"] = "Edited food"
    nutrition[0]["grams"] = 10
    assert confirmed == original


def test_optional_actual_member_d_accepts_payload_offline(monkeypatch):
    """Set D_ADVISOR_PATH to a reviewed local D module to run this smoke test.

    D is not bundled or required by B. This checks the input interface only;
    it makes no claim about the clinical correctness of D's output.
    """
    reference = os.environ.get("D_ADVISOR_PATH")
    if not reference:
        pytest.skip("Set D_ADVISOR_PATH to the reviewed member-D dietary_advisor.py")
    path = Path(reference)
    if not path.is_file():
        pytest.fail("D_ADVISOR_PATH does not point to an existing file")

    dotenv = pytest.importorskip("dotenv")
    edge_tts = pytest.importorskip("edge_tts")
    pytest.importorskip("pydantic")

    def forbid_network_or_tts(*_args, **_kwargs):
        raise AssertionError("The member-D compatibility check must stay offline")

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(socket, "create_connection", forbid_network_or_tts)
    monkeypatch.setattr(socket.socket, "connect", forbid_network_or_tts)
    monkeypatch.setattr(socket.socket, "connect_ex", forbid_network_or_tts)
    monkeypatch.setattr(edge_tts, "Communicate", forbid_network_or_tts)

    module_name = "_member_b_reviewed_d_reference"
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, module_name, module)
    spec.loader.exec_module(module)

    advisor = module.DietaryAdvisor(use_ai=False)
    assert advisor.genai_client is None
    assert advisor.api_key is None
    confirmed = confirm_dishes([
        {"name": "Rice", "grams": 150, "weight_source": "ai_estimate"},
        {"name": "Vegetables", "grams": 80, "portion": "half a bowl"},
        {"name": "Steamed fish", "grams": 120},
    ])
    payload = to_dietary_meal_data(confirmed)
    original = copy.deepcopy(payload)
    assert payload["total_grams"] == 350
    assert payload["unit"] == "g"
    assert advisor._normalize_dishes(payload["dishes"]) == payload["dishes"]

    result = advisor.evaluate_meal({"name": "Compatibility test", "conditions": []}, payload)
    assert payload == original
    assert isinstance(result, dict)
    assert [dish["name"] for dish in result["dish_assessments"]] == ["米飯", "蔬菜", "魚肉"]
    assert isinstance(result["engine_used"], str) and result["engine_used"]
