"""Offline B-to-C checks using C's real CSV in an isolated temporary database."""

import copy
import importlib.util
from pathlib import Path
import sqlite3

import pytest


@pytest.fixture(scope="module")
def nutrition(tmp_path_factory):
    root = Path(__file__).resolve().parents[2]
    required = [root / "nutrition.py", root / "build_db.py", root / "data/food_raw.csv"]
    if not all(path.exists() for path in required):
        pytest.skip("Member C's module and CSV are needed for the optional bridge check.")
    pytest.importorskip("pandas")
    modules = []
    for path in required[:2]:
        spec = importlib.util.spec_from_file_location(f"bridge_{path.stem}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        modules.append(module)
    nutrition_module, builder = modules
    database = tmp_path_factory.mktemp("nutrition_bridge") / "food.db"
    with sqlite3.connect(database) as connection:
        builder.load_foods(required[2]).to_sql("foods", connection, index=False)
        connection.execute("CREATE INDEX idx_food_name ON foods(name)")
    nutrition_module.DB_PATH = str(database)
    return nutrition_module


def sample_meal():
    """Illustrative weights only; no raw/cooked or meat-cut selection is inferred."""
    return {
        "dishes": [
            {"name": "蛋", "display_name": "Egg", "grams": 60, "weight_source": "ai_estimate"},
            {"name": "豬肉", "display_name": "Pork", "grams": 100, "weight_source": "user_entered"},
            {"name": "雞肉", "display_name": "Chicken", "grams": 200, "weight_source": "ai_estimate"},
        ],
        "total_grams": 360, "unit": "g", "source": "member_b", "confirmed": True,
    }


def test_generic_bilingual_names_do_not_select_processed_foods(nutrition):
    meal = sample_meal()
    original = copy.deepcopy(meal)
    result = nutrition.build_meal_data_from_b(meal)
    assert result["not_found"] == ["蛋", "豬肉", "雞肉"]
    assert result["is_partial"] is True
    assert result["ai_estimated_weight"] is True
    assert all(value is None for key, value in result.items() if key.startswith("total_"))
    assert sum(row["grams"] for row in result["dishes"]) == 360
    for expected, exported, detail in zip(meal["dishes"], result["dishes"], result["detail"]["dishes"]):
        assert all(exported[key] == value for key, value in expected.items())
        assert all(detail[key] == value for key, value in expected.items())
        assert detail["matched"] is False
        assert detail["nutrients"] is None
        assert detail["ingredients"] == []
        assert "sodium" not in exported
        assert "attributes" not in exported
    assert meal == original
    # C's top-level schema stays unchanged; original B data owns total_grams/unit/source.
    assert not {"total_grams", "unit", "source", "confirmed"}.intersection(result)


def test_explicit_catalogue_selection_preserves_names_weights_and_provenance(nutrition):
    meal = sample_meal()
    # These are explicit fixture choices, not defaults for Egg/Pork/Chicken.
    selected = ["雞水煮蛋", "豬大里肌", "去皮清肉平均值"]
    for row, database_name in zip(meal["dishes"], selected):
        row["database_name"] = database_name
    original = copy.deepcopy(meal)
    result = nutrition.build_meal_data_from_b(meal)
    assert result["not_found"] == []
    assert result["is_partial"] is False
    assert result["ai_estimated_weight"] is True
    assert result["has_estimated_portion"] is False
    assert sum(row["grams"] for row in result["dishes"]) == meal["total_grams"] == 360
    for expected, exported, detail in zip(meal["dishes"], result["dishes"], result["detail"]["dishes"]):
        assert all(exported[key] == value for key, value in expected.items())
        assert all(detail[key] == value for key, value in expected.items())
        assert detail["matched"] is True
        assert detail["ingredients"] == [expected["database_name"]]
        assert detail["nutrients"] is not None
    assert nutrition.build_meal_data_from_b(meal["dishes"]) == result
    assert meal == original


@pytest.mark.parametrize("database_name", ["雞蛋", "stale record", "", "   ", None, 123, [], {}])
def test_invalid_selection_does_not_fall_back_even_to_an_existing_name(nutrition, database_name):
    row = {"name": "雞水煮蛋", "display_name": "Egg", "grams": 60,
           "database_name": database_name, "weight_source": "user_entered"}
    original = copy.deepcopy(row)
    result = nutrition.build_meal_data_from_b([row])
    assert result["not_found"] == ["雞水煮蛋"]
    assert result["total_calories"] is None
    assert result["detail"]["dishes"][0]["ingredients"] == []
    assert row == original


def test_database_name_without_display_name_still_uses_exact_lookup(nutrition):
    row = {"name": "蛋", "grams": 60, "database_name": "雞蛋", "weight_source": "user_entered"}
    assert nutrition.build_meal_data_from_b([row])["not_found"] == ["蛋"]
    row["database_name"] = "雞水煮蛋"
    result = nutrition.build_meal_data_from_b([row])
    assert result["not_found"] == []
    assert result["dishes"][0]["name"] == "蛋"
    assert result["dishes"][0]["grams"] == 60
    assert result["dishes"][0]["database_name"] == "雞水煮蛋"


def test_existing_exact_machine_name_needs_no_database_override(nutrition):
    row = {"name": "白飯", "display_name": "White rice", "grams": 150, "weight_source": "user_entered"}
    result = nutrition.build_meal_data_from_b([row])
    assert result["not_found"] == []
    assert result["dishes"][0]["display_name"] == "White rice"
    assert result["detail"]["dishes"][0]["ingredients"] == ["白飯"]
    assert result["ai_estimated_weight"] is False


def test_decimal_grams_do_not_conflict_with_display_portion(nutrition):
    result = nutrition.build_meal_data_from_b([
        {"name": "白飯", "display_name": "White rice", "grams": 12.25},
    ])
    assert result["dishes"][0]["grams"] == 12.25
    assert result["dishes"][0]["portion"] == "12.25g"
    assert result["detail"]["dishes"][0]["grams"] == 12.25


def test_legacy_lookup_and_non_bilingual_output_stay_unchanged(nutrition):
    assert nutrition.find_food("雞蛋")["name"] == "雞蛋麵"
    assert nutrition.find_food("雞蛋", exact=True) is None
    assert nutrition.analyze_dish("雞蛋", 60)["matched"] is True
    assert nutrition.analyze_dish("雞蛋", 60, exact=True)["matched"] is False
    result = nutrition.build_meal_data([{"name": "白飯", "grams": 150}])
    row = result["dishes"][0]
    assert row["portion"] == "150g"
    assert set(row) == {"name", "portion", "attributes", "sodium"}
    assert result["not_found"] == []


def test_partially_matched_meal_keeps_totals_unknown_by_default(nutrition):
    rows = [
        {"name": "白飯", "display_name": "White rice", "grams": 150},
        {"name": "蛋", "display_name": "Egg", "grams": 60},
    ]
    result = nutrition.build_meal_data_from_b(rows)
    assert result["not_found"] == ["蛋"]
    assert result["total_calories"] is None
    assert all("sodium" not in row for row in result["dishes"])
    # Keep C's existing explicit opt-in for partial nutrient totals.
    partial = nutrition.build_meal_data_from_b(rows, allow_partial=True)
    assert partial["total_calories"] == result["detail"]["total"]["calories"]
    assert partial["is_partial"] is True
