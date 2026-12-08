"""測試五段介面流程；只替換供應商回應，不使用真實金鑰或照片。

Streamlit AppTest 尚不支援直接操作表格儲存格，因此依官方介面將
edited_rows / added_rows / deleted_rows 寫入 session_state，再執行 rerun。
"""

from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import dotenv
from PIL import Image
import pytest
from streamlit.testing.v1 import AppTest

from member_b.recognition import FoodRecognizer

APP = Path(__file__).resolve().parents[1] / "food_recognition.py"
FOODS = [
    {"name": "Egg", "name_zh": "蛋", "estimated_grams": 60},
    {"name": "Pork", "name_zh": "豬肉", "estimated_grams": 100},
    {"name": "Chicken", "name_zh": "雞肉", "estimated_grams": 200},
]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)

    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected provider call")

    monkeypatch.setattr(FoodRecognizer, "_generate", unexpected)


@pytest.fixture
def picture():
    def create(color="orange", format="PNG"):
        buffer = BytesIO()
        Image.new("RGB", (640, 400), color).save(buffer, format=format)
        return buffer.getvalue()
    return create


def start():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert not app.exception
    return app


def upload(app, data):
    app.radio(key="input_mode").set_value("Upload").run()
    app.file_uploader[0].set_value(("meal.png", data, "image/png")).run()
    assert not app.exception
    return app


def edit(app, rows=None, added=None, deleted=None):
    key = app.data_editor[0].key
    previous = app.session_state[key]
    changes = {
        "edited_rows": {int(index): dict(fields) for index, fields in previous["edited_rows"].items()},
        "added_rows": [dict(row) for row in previous["added_rows"]],
        "deleted_rows": list(previous["deleted_rows"]),
    }
    for index, fields in (rows or {}).items():
        changes["edited_rows"].setdefault(index, {}).update(fields)
    if added is not None:
        changes["added_rows"] = added
    if deleted is not None:
        changes["deleted_rows"] = deleted
    app.session_state[key] = changes
    app.run()
    assert not app.exception
    return app


def provider(monkeypatch, *, dishes=None, food=True, identified=True):
    calls = []
    payload = {
        "image_is_food": food, "can_identify": identified,
        "dishes": FOODS if dishes is None else dishes, "message": "Please review the ingredients and weights.",
    }
    def generate(_self, image):
        calls.append(image)
        return SimpleNamespace(text=json.dumps(payload))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-a-real-credential")
    monkeypatch.setattr(FoodRecognizer, "_generate", generate)
    return calls


def confirm(app):
    app.button(key="confirm").click().run()
    assert not app.exception
    return json.loads(app.json[0].value)


def test_initial_missing_key_and_english_ui():
    app = start()
    assert len(app.camera_input) == 1
    assert app.button(key="analyze").disabled
    assert app.button(key="confirm").disabled
    assert not app.get("download_button")
    assert [item.value for item in app.subheader] == [
        "1. Add a photo", "2. Prepare the photo", "3. Identify ingredients",
        "4. Review ingredients and weight", "5. Export the meal",
    ]
    assert any("not configured" in item.value for item in app.info)


def test_manual_total_and_reconfirmation():
    app = start()
    app.radio(key="input_mode").set_value("Manual").run()
    edit(app, {0: {"Food": "Egg", "Grams": 60}}, added=[
        {"Food": "Pork", "Grams": 100}, {"Food": "Chicken", "Grams": 200},
    ])
    meal = confirm(app)
    assert meal["total_grams"] == 360 and meal["unit"] == "g"
    assert [row["name"] for row in meal["dishes"]] == ["蛋", "豬肉", "雞肉"]
    assert [row["display_name"] for row in meal["dishes"]] == ["Egg", "Pork", "Chicken"]
    assert any(item.value == "Egg — 60 g" for item in app.text)
    assert all(row["weight_source"] == "user_entered" for row in meal["dishes"])
    assert app.metric[0].value == "360 g"
    assert len(app.get("download_button")) == 2
    edit(app, {0: {"Grams": 70}})
    assert not app.metric and not app.get("download_button")
    assert confirm(app)["total_grams"] == 370


def test_ai_call_once_and_weight_origin_even_after_reverting(monkeypatch, picture):
    calls = provider(monkeypatch)
    app = upload(start(), picture())
    assert calls == []
    app.button(key="analyze").click().run()
    assert not app.exception and len(calls) == 1
    assert calls[0].jpeg_bytes.startswith(b"\xff\xd8")
    assert app.data_editor[0].value["Grams"].tolist() == [60, 100, 200]
    edit(app, {0: {"Food": "Boiled egg"}})
    meal = confirm(app)
    assert meal["total_grams"] == 360
    assert all(row["weight_source"] == "ai_estimate" for row in meal["dishes"])
    edit(app, {1: {"Grams": 150}})
    assert not app.metric and not app.get("download_button")
    assert confirm(app)["total_grams"] == 410
    edit(app, {1: {"Grams": 100}})
    meal = confirm(app)
    assert meal["total_grams"] == 360
    assert meal["dishes"][1]["weight_source"] == "user_entered"
    assert meal["dishes"][0]["weight_source"] == "ai_estimate"
    assert len(calls) == 1


def test_add_delete_keeps_stable_weight_origin(monkeypatch, picture):
    provider(monkeypatch)
    app = upload(start(), picture())
    app.button(key="analyze").click().run()
    edit(app, {1: {"Grams": 150}}, added=[{"Food": "Bread", "Grams": 40}], deleted=[0])
    meal = confirm(app)
    assert [row["name"] for row in meal["dishes"]] == ["豬肉", "雞肉", "麵包"]
    assert [row["weight_source"] for row in meal["dishes"]] == ["user_entered", "ai_estimate", "user_entered"]
    assert meal["total_grams"] == 390


@pytest.mark.parametrize("grams", [None, 0, float("nan"), float("inf")])
def test_missing_or_invalid_weight_cannot_export_partial_total(monkeypatch, picture, grams):
    provider(monkeypatch, dishes=[FOODS[0], {"name": "Pork", "estimated_grams": None}])
    app = upload(start(), picture())
    app.button(key="analyze").click().run()
    if grams is not None:
        edit(app, {1: {"Grams": grams}})
    app.button(key="confirm").click().run()
    assert not app.exception and app.error
    assert not app.metric and not app.get("download_button")
    edit(app, {1: {"Grams": 100}})
    assert confirm(app)["total_grams"] == 160


@pytest.mark.parametrize("change", ["photo", "rotation", "crop"])
def test_photo_or_processing_change_clears_confirmation(monkeypatch, picture, change):
    calls = provider(monkeypatch)
    app = upload(start(), picture())
    app.button(key="analyze").click().run()
    confirm(app)
    if change == "photo":
        app.file_uploader[0].set_value(("other.png", picture("green"), "image/png")).run()
    elif change == "rotation":
        app.selectbox(key="rotation").set_value(90).run()
    else:
        app.checkbox(key="crop_enabled").check().run()
        app.slider(key="crop_x").set_value((10, 90)).run()
    assert not app.exception and app.session_state.result is None
    assert not app.metric and not app.get("download_button")
    assert len(calls) == 1


def test_camera_capture_and_clear(monkeypatch, picture):
    calls = provider(monkeypatch)
    app = start()
    app.camera_input[0].upload("meal.jpg", picture(format="JPEG")).run()
    assert calls == []
    app.button(key="analyze").click().run()
    confirm(app)
    app.camera_input[0].clear().run()
    assert not app.exception and not app.get("download_button")
    assert app.button(key="analyze").disabled and len(calls) == 1


def test_invalid_photo_and_api_failure_allow_manual_entry(monkeypatch, picture):
    provider(monkeypatch)
    app = upload(start(), b"not an image")
    assert app.error and app.button(key="analyze").disabled
    def timeout(*args):
        raise TimeoutError()
    monkeypatch.setattr(FoodRecognizer, "_generate", timeout)
    app.file_uploader[0].set_value(("meal.png", picture(), "image/png")).run()
    app.button(key="analyze").click().run()
    assert not app.exception and app.session_state.result["error_code"] == "timeout"
    assert not app.get("download_button")
    edit(app, {0: {"Food": "Bread", "Grams": 80}})
    assert confirm(app)["dishes"] == [{
        "name": "麵包", "display_name": "Bread", "grams": 80, "weight_source": "user_entered",
    }]


@pytest.mark.parametrize("food", [False, True])
def test_no_food_or_uncertain_never_invents_dishes(monkeypatch, picture, food):
    provider(monkeypatch, dishes=[], food=food, identified=False)
    app = upload(start(), picture())
    app.button(key="analyze").click().run()
    assert not app.exception
    assert app.session_state.result["status"] == ("uncertain" if food else "no_food")
    assert app.session_state.candidates == []
    assert not app.metric and not app.get("download_button")


def test_canonical_ingredient_is_shown_and_mixed_dish_cannot_export():
    app = start()
    app.radio(key="input_mode").set_value("Manual").run()
    edit(app, {0: {"Food": "Grilled chicken", "Grams": 100}})
    meal = confirm(app)
    assert meal["dishes"] == [{
        "name": "雞肉", "display_name": "Chicken", "grams": 100, "weight_source": "user_entered",
    }]
    assert any(item.value == "Chicken — 100 g" for item in app.text)
    edit(app, {0: {"Food": "Chicken fried rice"}})
    assert not app.metric and not app.get("download_button")
    app.button(key="confirm").click().run()
    assert not app.exception and app.error
    assert "mixed dish" in app.error[0].value
    assert not app.metric and not app.get("download_button")


def test_bilingual_ai_summary_and_stale_mapping_review(monkeypatch, picture):
    calls = provider(monkeypatch)
    app = upload(start(), picture())
    app.button(key="analyze").click().run()
    meal = confirm(app)
    assert [row["name"] for row in meal["dishes"]] == ["蛋", "豬肉", "雞肉"]
    assert [row["display_name"] for row in meal["dishes"]] == ["Egg", "Pork", "Chicken"]
    assert app.metric[0].value == "360 g"
    assert all("database_name" not in row for row in meal["dishes"])
    assert [item.value for item in app.text] == ["Egg — 60 g", "Pork — 100 g", "Chicken — 200 g"]

    chosen_entry = "雞蛋（測試資料庫項目）"
    edit(app, {0: {"Database": chosen_entry}})
    assert not app.get("download_button")
    assert confirm(app)["dishes"][0]["database_name"] == chosen_entry
    edit(app, {0: {"Food": "Pork"}})
    assert not app.get("download_button") and not app.metric
    assert app.data_editor[0].value.iloc[0]["Chinese"] == "豬肉"
    assert app.data_editor[0].value.iloc[0]["Database"] == ""
    meal = confirm(app)
    assert meal["dishes"][0]["name"] == "豬肉"
    assert "database_name" not in meal["dishes"][0]

    # 未知英文名稱不能沿用前一項食材的中文或資料庫選擇。
    edit(app, {0: {"Food": "Amaranth seeds"}})
    assert app.data_editor[0].value.iloc[0]["Chinese"] == ""
    app.button(key="confirm").click().run()
    assert not app.exception and app.error and not app.get("download_button")
    edit(app, {0: {"Chinese": "莧籽"}})
    meal = confirm(app)
    assert meal["dishes"][0]["name"] == "莧籽"
    assert meal["dishes"][0]["display_name"].lower() == "amaranth seeds"
    assert len(calls) == 1


def test_new_row_preserves_explicit_chinese_and_database_name():
    app = start()
    app.radio(key="input_mode").set_value("Manual").run()
    chosen_entry = "莧籽（測試資料庫項目）"
    edit(app, {0: {
        "Food": "Amaranth seeds", "Chinese": "莧籽", "Database": chosen_entry, "Grams": 80,
    }})
    assert app.data_editor[0].value.iloc[0]["Chinese"] == "莧籽"
    assert app.data_editor[0].value.iloc[0]["Database"] == chosen_entry
    meal = confirm(app)
    assert meal["dishes"][0] == {
        "name": "莧籽", "display_name": "Amaranth seeds", "database_name": chosen_entry,
        "grams": 80, "weight_source": "user_entered",
    }
