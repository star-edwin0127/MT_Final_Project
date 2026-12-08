"""UI regression tests. Provider calls are replaced only inside these tests.

The tests use real Streamlit widgets, real image preprocessing, the real
recognition response validator, and the real confirmation/export boundary.
No external API request or personal image is needed.
"""

from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import dotenv
from PIL import Image, ImageDraw
import pytest
from streamlit.testing.v1 import AppTest

from member_b.recognition import FoodRecognizer


APP = Path(__file__).resolve().parents[1] / "food_recognition.py"


@pytest.fixture(autouse=True)
def offline_environment(monkeypatch):
    """Never read a developer's real .env or make an accidental API call."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)

    def unexpected_call(*args, **kwargs):
        pytest.fail("The UI attempted an unexpected provider call")

    monkeypatch.setattr(FoodRecognizer, "_generate", unexpected_call)


@pytest.fixture
def picture():
    def create(*, color=(205, 175, 120), format="PNG"):
        image = Image.new("RGB", (640, 400), color)
        draw = ImageDraw.Draw(image)
        for x in range(0, 640, 24):
            draw.line((x, 0, x, 400), fill=(70, 85, 40), width=3)
        buffer = BytesIO()
        image.save(buffer, format=format)
        return buffer.getvalue()

    return create


def _start() -> AppTest:
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert not app.exception
    return app


def _field(app: AppTest, name: str, index: int = 0):
    return [item for item in app.text_input if item.key.startswith(f"mb_{name}_")][index]


def _upload(app: AppTest, image: bytes) -> AppTest:
    app.radio(key="mb_input_mode").set_value("選照片").run()
    app.file_uploader[0].set_value(("meal.png", image, "image/png")).run()
    assert not app.exception
    return app


def _mock_provider(monkeypatch, *, image_is_food=True, can_identify=True, dishes=None):
    calls = []
    response = {
        "image_is_food": image_is_food,
        "can_identify": can_identify,
        "dishes": dishes if dishes is not None else [{
            "name": "青菜", "estimated_grams": 120,
            "alternatives": ["菠菜"], "visual_notes": "看得到綠色葉菜",
        }],
        "message": "請確認照片中的菜色。",
    }

    def generate(_recognizer, image):
        calls.append(image)
        return SimpleNamespace(text=json.dumps(response, ensure_ascii=False))

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-a-real-credential")
    monkeypatch.setattr(FoodRecognizer, "_generate", generate)
    return calls


def test_initial_missing_key_has_no_candidates_or_network():
    app = _start()
    assert len(app.camera_input) == 1
    assert app.button(key="mb_analyze").disabled
    assert app.button(key="mb_confirm_meal").disabled
    assert app.session_state.mb_rows == []
    assert app.session_state.mb_result is None
    assert not app.get("download_button")
    assert any("AI 辨識尚未設定" in item.value for item in app.info)


def test_manual_entry_without_key_exports_only_after_confirmation():
    app = _start()
    app.radio(key="mb_input_mode").set_value("手動填寫").run()
    _field(app, "name").set_value("蒸蛋")
    _field(app, "portion").set_value("半碗")
    _field(app, "grams").set_value("60")
    app.run()
    assert not app.get("download_button")

    app.button(key="mb_confirm_meal").click().run()
    assert not app.exception
    payload = json.loads(app.json[0].value)
    assert payload == {
        "dishes": [{"name": "蒸蛋", "portion": "60 g", "grams": 60, "weight_source": "user_entered"}],
        "total_grams": 60, "unit": "g", "source": "member_b", "confirmed": True,
    }
    assert len(app.get("download_button")) == 2
    assert app.session_state.mb_confirmed[0]["source"] == "manual"
    assert app.session_state.mb_confirmed[0]["grams"] == 60
    assert app.metric[0].value == "60 g"

    _field(app, "name").set_value("豆腐").run()
    assert not app.exception
    assert not app.get("download_button")
    assert not app.metric
    assert app.session_state.mb_confirmed is None
    app.button(key="mb_confirm_meal").click().run()
    assert json.loads(app.json[0].value)["dishes"][0]["name"] == "豆腐"


def test_photo_preview_with_missing_key_stays_manual(picture):
    app = _upload(_start(), picture())
    assert app.button(key="mb_analyze").disabled
    assert app.session_state.mb_rows == []
    app.button(key="mb_add_dish").click().run()
    _field(app, "name").set_value("白飯")
    _field(app, "grams").set_value("180")
    app.run()
    app.button(key="mb_confirm_meal").click().run()
    assert not app.exception
    assert app.session_state.mb_confirmed[0]["source"] == "manual"
    assert json.loads(app.json[0].value)["dishes"] == [
        {"name": "白飯", "grams": 180, "weight_source": "user_entered"},
    ]


def test_real_pipeline_runs_once_only_after_explicit_ai_click(monkeypatch, picture):
    calls = _mock_provider(monkeypatch)
    app = _upload(_start(), picture())
    assert calls == []
    assert not app.button(key="mb_analyze").disabled
    app.button(key="mb_analyze").click().run()
    assert not app.exception
    assert len(calls) == 1
    assert calls[0].jpeg_bytes.startswith(b"\xff\xd8")
    assert app.session_state.mb_result["status"] == "ok"
    assert _field(app, "name").value == "青菜"
    assert _field(app, "grams").value == "120"
    assert app.session_state.mb_rows[0]["weight_source"] == "ai_estimate"
    assert any("AI 粗估，非秤重" in item.value for item in app.caption)
    assert not app.get("download_button")

    _field(app, "name").set_value("炒菠菜")
    _field(app, "portion").set_value("半盤")
    _field(app, "grams").set_value("125")
    app.run()
    assert len(calls) == 1
    app.button(key="mb_confirm_meal").click().run()
    assert not app.exception
    assert len(calls) == 1
    assert app.session_state.mb_confirmed[0]["source"] == "ai_confirmed"
    assert json.loads(app.json[0].value)["dishes"] == [
        {"name": "炒菠菜", "portion": "125 g", "grams": 125, "weight_source": "user_entered"}
    ]
    # Export normalization must not overwrite what the person is editing.
    assert _field(app, "portion").value == "半盤"
    _field(app, "grams").set_value("130").run()
    assert app.session_state.mb_confirmed is None
    assert not app.get("download_button")
    assert not app.metric
    assert len(calls) == 1
    app.button(key="mb_confirm_meal").click().run()
    assert app.metric[0].value == "130 g"
    assert json.loads(app.json[0].value)["total_grams"] == 130


@pytest.mark.parametrize("change", ["rotation", "new_photo", "crop"])
def test_changed_photo_or_processing_invalidates_candidates_and_exports(monkeypatch, picture, change):
    calls = _mock_provider(monkeypatch)
    app = _upload(_start(), picture())
    app.button(key="mb_analyze").click().run()
    app.button(key="mb_confirm_meal").click().run()
    assert len(app.get("download_button")) == 2

    if change == "rotation":
        app.selectbox(key="mb_rotation").set_value("向右轉 90 度").run()
    elif change == "new_photo":
        app.file_uploader[0].set_value(("other.png", picture(color=(80, 160, 90)), "image/png")).run()
    else:
        app.checkbox(key="mb_crop_enabled").check().run()
        app.slider(key="mb_crop_x").set_value((10, 90)).run()
    assert not app.exception
    assert app.session_state.mb_result is None
    assert app.session_state.mb_rows == []
    assert app.session_state.mb_confirmed is None
    assert not app.get("download_button")
    assert not app.metric
    assert len(calls) == 1


def test_camera_capture_and_clear_never_reuse_old_confirmation(monkeypatch, picture):
    calls = _mock_provider(monkeypatch)
    app = _start()
    app.camera_input[0].upload("capture.jpg", picture(format="JPEG")).run()
    assert calls == []
    app.button(key="mb_analyze").click().run()
    app.button(key="mb_confirm_meal").click().run()
    assert len(app.get("download_button")) == 2
    app.camera_input[0].clear().run()
    assert not app.exception
    assert not app.get("download_button")
    assert app.session_state.mb_result is None
    assert app.session_state.mb_rows == []
    assert app.button(key="mb_analyze").disabled
    assert len(calls) == 1


def test_add_remove_and_reset_preserve_only_current_meal():
    app = _start()
    app.radio(key="mb_input_mode").set_value("手動填寫").run()
    _field(app, "name").set_value("白飯")
    _field(app, "grams").set_value("180")
    app.run()
    first_id = app.session_state.mb_rows[0]["id"]
    app.button(key="mb_add_dish").click().run()
    _field(app, "name", 1).set_value("蒸蛋")
    _field(app, "grams", 1).set_value("60")
    app.run()
    app.button(key="mb_confirm_meal").click().run()
    assert len(app.session_state.mb_confirmed) == 2
    app.button(key=f"mb_remove_{first_id}").click().run()
    assert not app.exception
    assert _field(app, "name").value == "蒸蛋"
    assert app.session_state.mb_confirmed is None
    assert not app.get("download_button")
    app.button(key="mb_reset").click().run()
    assert not app.exception
    assert len(app.session_state.mb_rows) == 1
    assert _field(app, "name").value == ""
    assert app.session_state.mb_confirmed is None


@pytest.mark.parametrize("weight", ["", "0", "-5", "NaN", "abc"])
def test_invalid_weight_cannot_be_exported(weight):
    app = _start()
    app.radio(key="mb_input_mode").set_value("手動填寫").run()
    _field(app, "name").set_value("白飯")
    _field(app, "grams").set_value(weight)
    app.run()
    app.button(key="mb_confirm_meal").click().run()
    assert not app.exception
    assert app.error
    assert app.session_state.mb_confirmed is None
    assert not app.get("download_button")


def test_invalid_photo_shows_actionable_error_without_fake_result(monkeypatch):
    _mock_provider(monkeypatch)
    app = _upload(_start(), b"not an image")
    assert app.error
    assert app.button(key="mb_analyze").disabled
    assert app.session_state.mb_result is None
    assert app.session_state.mb_rows == []
    assert not app.get("download_button")


def test_timeout_displays_failure_and_allows_manual_fallback(monkeypatch, picture):
    calls = []

    def timeout(_recognizer, image):
        calls.append(image)
        raise TimeoutError("test timeout")

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-a-real-credential")
    monkeypatch.setattr(FoodRecognizer, "_generate", timeout)
    app = _upload(_start(), picture())
    app.button(key="mb_analyze").click().run()
    assert not app.exception
    assert any("逾時" in error.value for error in app.error)
    assert app.session_state.mb_result["error_code"] == "timeout"
    assert app.session_state.mb_rows == []
    assert not app.get("download_button")
    app.button(key="mb_add_dish").click().run()
    _field(app, "name").set_value("麵包")
    _field(app, "grams").set_value("80")
    app.run()
    app.button(key="mb_confirm_meal").click().run()
    assert not app.exception
    assert app.session_state.mb_confirmed[0]["source"] == "manual"
    assert len(calls) == 1


@pytest.mark.parametrize("status", ["no_food", "uncertain"])
def test_no_food_or_uncertain_never_invents_dishes(monkeypatch, picture, status):
    calls = _mock_provider(
        monkeypatch, image_is_food=status == "uncertain", can_identify=False, dishes=[],
    )
    app = _upload(_start(), picture())
    app.button(key="mb_analyze").click().run()
    assert not app.exception
    assert app.session_state.mb_result["status"] == status
    assert app.session_state.mb_rows == []
    assert not app.get("download_button")
    assert len(calls) == 1


def test_ai_food_weights_total_360_and_edit_provenance(monkeypatch, picture):
    calls = _mock_provider(monkeypatch, dishes=[
        {"name": "蛋", "estimated_grams": 60},
        {"name": "豬肉", "estimated_grams": 100},
        {"name": "雞肉", "estimated_grams": 200},
    ])
    app = _upload(_start(), picture())
    app.button(key="mb_analyze").click().run()
    assert [_field(app, "grams", index).value for index in range(3)] == ["60", "100", "200"]
    assert not app.metric

    # Renaming the food does not turn an unchanged AI estimate into a measurement.
    _field(app, "name").set_value("雞蛋").run()
    app.button(key="mb_confirm_meal").click().run()
    assert not app.exception
    payload = json.loads(app.json[0].value)
    assert payload["dishes"] == [
        {"name": "雞蛋", "grams": 60, "weight_source": "ai_estimate"},
        {"name": "豬肉", "grams": 100, "weight_source": "ai_estimate"},
        {"name": "雞肉", "grams": 200, "weight_source": "ai_estimate"},
    ]
    assert payload["total_grams"] == 360
    assert payload["unit"] == "g"
    assert app.metric[0].label == "總重量"
    assert app.metric[0].value == "360 g"
    assert any(item.value == "雞蛋　60 g" for item in app.text)
    assert any(item.value == "豬肉　100 g" for item in app.text)
    assert any(item.value == "雞肉　200 g" for item in app.text)

    _field(app, "grams", 1).set_value("150").run()
    assert not app.get("download_button")
    assert not app.metric
    assert app.session_state.mb_rows[1]["weight_source"] == "user_entered"
    app.button(key="mb_confirm_meal").click().run()
    payload = json.loads(app.json[0].value)
    assert payload["total_grams"] == 410
    assert app.metric[0].value == "410 g"
    assert payload["dishes"][0]["weight_source"] == "ai_estimate"
    assert payload["dishes"][1]["weight_source"] == "user_entered"
    assert len(calls) == 1


def test_missing_ai_weight_blocks_partial_total_until_user_supplies_it(monkeypatch, picture):
    _mock_provider(monkeypatch, dishes=[
        {"name": "蛋", "estimated_grams": 60},
        {"name": "豬肉", "estimated_grams": None},
    ])
    app = _upload(_start(), picture())
    app.button(key="mb_analyze").click().run()
    assert _field(app, "grams", 1).value == ""
    app.button(key="mb_confirm_meal").click().run()
    assert not app.exception
    assert any("第 2 道食物還沒有公克數" in item.value for item in app.error)
    assert app.session_state.mb_confirmed is None
    assert not app.get("download_button")
    assert not app.metric  # Never present the known 60 g as a complete meal total.

    _field(app, "grams", 1).set_value("100").run()
    app.button(key="mb_confirm_meal").click().run()
    assert not app.exception
    payload = json.loads(app.json[0].value)
    assert payload["total_grams"] == 160
    assert payload["dishes"][0]["weight_source"] == "ai_estimate"
    assert payload["dishes"][1]["weight_source"] == "user_entered"
