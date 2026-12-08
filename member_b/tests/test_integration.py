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
    confirm_dishes,
    to_dietary_meal_data,
    to_nutrition_input,
)


def test_confirm_normalizes_editor_data_without_mutating_it():
    rows = [
        {"name": "  蒸\n 雞肉  ", "portion": "  半 碗  ", "grams": 120,
         "weight_source": "ai_estimate", "model_confidence": 0.99},
        {"name": "白飯", "portion": "", "grams": 150},
        {"name": " ", "portion": None, "grams": None, "weight_source": "user_entered"},
        {},
    ]
    original = copy.deepcopy(rows)
    assert confirm_dishes(rows, source="ai_confirmed") == [
        {"name": "蒸 雞肉", "portion": "120 g", "grams": 120,
         "weight_source": "ai_estimate", "source": "ai_confirmed", "confirmed": True},
        {"name": "白飯", "grams": 150, "weight_source": "user_entered",
         "source": "ai_confirmed", "confirmed": True},
    ]
    assert rows == original


@pytest.mark.parametrize("rows", [None, {}, "白飯", (), ["白飯"], [None]])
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
        confirm_dishes([{"name": "白飯", "grams": 150}], source=source)


@pytest.mark.parametrize("weight_source", ["manual", "ai", "", None, True, {}])
def test_unknown_weight_source_is_rejected(weight_source):
    with pytest.raises(ValueError, match="weight_source"):
        confirm_dishes([{"name": "白飯", "grams": 150, "weight_source": weight_source}])


@pytest.mark.parametrize("name", [None, "", " ", 123, True, [], "菜" * (MAX_NAME_LENGTH + 1), "白\x00飯", "\u200b"])
def test_invalid_filled_food_names_are_rejected(name):
    with pytest.raises(ValueError):
        confirm_dishes([{"name": name, "portion": "半碗", "grams": 150}])


@pytest.mark.parametrize("portion", [123, True, [], "碗" * (MAX_PORTION_LENGTH + 1), "半\x00碗"])
def test_invalid_portion_text_is_rejected(portion):
    with pytest.raises(ValueError):
        confirm_dishes([{"name": "白飯", "portion": portion, "grams": 150}])


@pytest.mark.parametrize("grams", [True, False, 0, -1, float("nan"), float("inf"), -float("inf"), "150", "150kg", [], {}])
def test_non_positive_non_finite_or_non_numeric_grams_are_rejected(grams):
    with pytest.raises(ValueError, match="公克數"):
        confirm_dishes([{"name": "白飯", "grams": grams}])


def test_filled_row_without_a_name_is_not_silently_dropped():
    with pytest.raises(ValueError):
        confirm_dishes([{"name": "青菜", "grams": 80}, {"name": "", "grams": 100}])
    with pytest.raises(ValueError):
        confirm_dishes([{"name": "青菜", "grams": 80}, {"note": "有資料卻沒有菜名"}])


@pytest.mark.parametrize("row", [
    {"name": "白飯"},
    {"name": "白飯", "grams": None},
    {"name": "白飯", "grams": ""},
    {"name": "白飯", "grams": " "},
    {"name": "白飯", "portion": "半碗"},
])
def test_every_named_row_needs_a_numeric_weight(row):
    with pytest.raises(ValueError, match="公克數"):
        confirm_dishes([{"name": "青菜", "grams": 80}, row])


def test_explicit_weight_is_authoritative_and_consistent_in_both_exports():
    confirmed = confirm_dishes([
        {"name": "白飯", "grams": 150.0, "portion": "300g"},
        {"name": "青菜", "grams": 85.5},
    ])
    assert confirmed[0]["portion"] == "150 g"
    assert confirmed[0]["grams"] == 150
    assert to_dietary_meal_data(confirmed) == {
        "dishes": [
            {"name": "白飯", "grams": 150, "weight_source": "user_entered", "portion": "150 g"},
            {"name": "青菜", "grams": 85.5, "weight_source": "user_entered"},
        ],
        "total_grams": 235.5,
        "unit": "g",
        "source": "member_b",
        "confirmed": True,
    }
    assert to_nutrition_input(confirmed) == [
        {"name": "白飯", "grams": 150}, {"name": "青菜", "grams": 85.5},
    ]


def test_requested_egg_pork_chicken_example_totals_360_grams():
    confirmed = confirm_dishes([
        {"name": "蛋", "grams": 60, "weight_source": "ai_estimate"},
        {"name": "豬肉", "grams": 100},
        {"name": "雞肉", "grams": 200, "weight_source": "ai_estimate"},
    ], source="ai_confirmed")
    meal = to_dietary_meal_data(confirmed)
    assert meal == {
        "dishes": [
            {"name": "蛋", "grams": 60, "weight_source": "ai_estimate"},
            {"name": "豬肉", "grams": 100, "weight_source": "user_entered"},
            {"name": "雞肉", "grams": 200, "weight_source": "ai_estimate"},
        ],
        "total_grams": 360,
        "unit": "g",
        "source": "member_b",
        "confirmed": True,
    }
    assert to_nutrition_input(confirmed) == [
        {"name": "蛋", "grams": 60}, {"name": "豬肉", "grams": 100}, {"name": "雞肉", "grams": 200},
    ]
    # An exported payload must be usable by strict JSON clients (NaN is not JSON).
    assert json.loads(json.dumps(meal, allow_nan=False)) == meal


def test_unrequested_nutrition_and_model_fields_are_not_exported():
    confirmed = confirm_dishes([
        {"name": "白飯", "grams": 150, "calories": 999, "sodium": 50, "confidence": 0.99},
    ])
    meal = to_dietary_meal_data(confirmed)
    assert meal["dishes"] == [{"name": "白飯", "grams": 150, "weight_source": "user_entered"}]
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
        {"name": f"菜色 {index}", "grams": grams}
        for index, grams in enumerate(weights, start=1)
    ])
    meal = to_dietary_meal_data(confirmed)
    assert meal["total_grams"] == expected
    assert json.loads(json.dumps(meal, allow_nan=False))["total_grams"] == expected


@pytest.mark.parametrize("weights", [[1e308, 1e308], [10**400]])
def test_overflowing_total_is_rejected_during_confirmation(weights):
    with pytest.raises(ValueError, match="總公克數"):
        confirm_dishes([{"name": f"菜色 {index}", "grams": grams} for index, grams in enumerate(weights)])


@pytest.mark.parametrize("grams", [1e308, 10**300, 5e-324])
def test_finite_numeric_weights_do_not_create_unexportable_portion_labels(grams):
    confirmed = confirm_dishes([{"name": "白飯", "grams": grams, "portion": "1 碗"}])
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
    with pytest.raises(ValueError, match="確認"):
        adapter([{"name": "白飯", "grams": 150, "confirmed": marker}])


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_one_unconfirmed_row_blocks_the_entire_export(adapter):
    rows = confirm_dishes([{"name": "白飯", "grams": 150}]) + [{"name": "青菜", "grams": 80}]
    with pytest.raises(ValueError, match="確認"):
        adapter(rows)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
@pytest.mark.parametrize("rows", [[], {}, None, ["白飯"]])
def test_export_rejects_invalid_or_empty_container(adapter, rows):
    with pytest.raises(ValueError):
        adapter(rows)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_export_revalidates_a_dict_changed_after_confirmation(adapter):
    confirmed = confirm_dishes([{"name": "白飯", "grams": 150}])
    confirmed[0]["grams"] = float("nan")
    with pytest.raises(ValueError, match="公克數"):
        adapter(confirmed)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_export_rejects_missing_weight_even_with_a_confirmation_marker(adapter):
    with pytest.raises(ValueError, match="公克數"):
        adapter([{"name": "白飯", "confirmed": True}])


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_export_rejects_invalid_weight_source_after_confirmation(adapter):
    confirmed = confirm_dishes([{"name": "白飯", "grams": 150}])
    confirmed[0]["weight_source"] = "unknown"
    with pytest.raises(ValueError, match="weight_source"):
        adapter(confirmed)


@pytest.mark.parametrize("adapter", [to_dietary_meal_data, to_nutrition_input])
def test_export_rechecks_total_after_confirmed_weights_change(adapter):
    confirmed = confirm_dishes([{"name": "白飯", "grams": 150}, {"name": "青菜", "grams": 80}])
    for dish in confirmed:
        dish["grams"] = 1e308
    with pytest.raises(ValueError, match="總公克數"):
        adapter(confirmed)


def test_exports_are_independent_copies_and_preserve_confirmed_rows():
    confirmed = confirm_dishes([
        {"name": "白飯", "grams": 150, "weight_source": "ai_estimate"},
    ], source="ai_confirmed")
    original = copy.deepcopy(confirmed)
    meal = to_dietary_meal_data(confirmed)
    assert meal["dishes"][0]["weight_source"] == "ai_estimate"
    nutrition = to_nutrition_input(confirmed)
    meal["dishes"][0]["name"] = "改名"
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
        {"name": "白飯", "grams": 150, "weight_source": "ai_estimate"},
        {"name": "青菜", "grams": 80, "portion": "半碗"},
        {"name": "蒸魚", "grams": 120},
    ])
    payload = to_dietary_meal_data(confirmed)
    original = copy.deepcopy(payload)
    assert payload["total_grams"] == 350
    assert payload["unit"] == "g"
    assert advisor._normalize_dishes(payload["dishes"]) == payload["dishes"]

    result = advisor.evaluate_meal({"name": "相容性測試", "conditions": []}, payload)
    assert payload == original
    assert isinstance(result, dict)
    assert [dish["name"] for dish in result["dish_assessments"]] == ["白飯", "青菜", "蒸魚"]
    assert isinstance(result["engine_used"], str) and result["engine_used"]
