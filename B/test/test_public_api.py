"""確認組員只匯入兩個函式，就能完成照片辨識與餐點交接。"""

import io
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from member_b import build_meal, recognize_food
from member_b.recognition import FoodRecognizer


def picture():
    output = io.BytesIO()
    Image.new("RGB", (128, 128), "orange").save(output, format="PNG")
    return output.getvalue()


def test_public_import_does_not_load_ui_or_vision_dependencies():
    result = subprocess.run(
        [sys.executable, "-c", (
            "from member_b import recognize_food, build_meal; import sys; "
            "assert 'streamlit' not in sys.modules; assert 'cv2' not in sys.modules; "
            "assert 'google.genai' not in sys.modules"
        )],
        cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr


def test_public_invalid_photo_has_structured_english_error():
    result = recognize_food(b"not an image", api_key="")
    assert result["status"] == "error"
    assert result["error_code"] == "invalid_image"
    assert result["dishes"] == []
    assert result["requires_confirmation"] is True
    assert result["message"].isascii()


def test_public_missing_key_does_not_call_provider(monkeypatch):
    def unexpected_call(*args):
        raise AssertionError("Provider must not be called without a key")
    monkeypatch.setattr(FoodRecognizer, "_generate", unexpected_call)
    result = recognize_food(picture(), api_key="")
    assert result["error_code"] == "missing_api_key"
    assert result["dishes"] == []


def test_photo_candidates_and_confirmed_meal_are_separate(monkeypatch):
    calls = []

    def provider(self, image):
        calls.append(image)
        return SimpleNamespace(text=json.dumps({
            "image_is_food": True, "can_identify": True,
            "dishes": [{"name": "Egg", "estimated_grams": 60}],
            "message": "An egg is visible.",
        }))

    monkeypatch.setattr(FoodRecognizer, "_generate", provider)
    result = recognize_food(picture(), api_key="test-key")
    assert result["status"] == "ok"
    assert result["dishes"][0]["estimated_grams"] == 60
    assert result["dishes"][0]["name"] == "Egg"
    assert result["dishes"][0]["name_zh"] == "蛋"
    assert "total_grams" not in result
    assert result["requires_confirmation"] is True
    assert len(calls) == 1
    assert calls[0].jpeg_bytes.startswith(b"\xff\xd8")

    # 第二步只在使用者確認後執行，不需要再次辨識。
    meal = build_meal([
        {"name": "Egg", "grams": 60, "weight_source": "ai_estimate"},
        {"name": "Pork", "grams": 100},
        {"name": "Chicken", "grams": 200},
    ], source="ai_confirmed")
    assert meal["confirmed"] is True
    assert meal["total_grams"] == 360
    assert meal["dishes"][0]["weight_source"] == "ai_estimate"
    assert [dish["name"] for dish in meal["dishes"]] == ["蛋", "豬肉", "雞肉"]
    assert [dish["display_name"] for dish in meal["dishes"]] == ["Egg", "Pork", "Chicken"]
    assert all("database_name" not in dish for dish in meal["dishes"])
    assert len(calls) == 1
