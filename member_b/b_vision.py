"""B 組：一張餐點照片 → Gemini 辨識 → 與舊版相容的資料格式。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .b_parse import parse_ai as _parse_ai
from .gemini_image import InvalidPhoto, preprocess_image

DEFAULT_MODEL = "gemini-3.8-flash"
PROMPT = """你是台灣餐點影像辨識器。根據這張照片，只回傳一個 JSON 物件，不要 Markdown：
{
 "dish_name_en": "Shrimp Fried Rice",
 "ingredients": [
   {"name": "蝦仁", "name_en": "Shrimp", "grams": 60, "cooking_method": "炒"},
   {"name": "白飯", "name_en": "Rice", "grams": 200, "cooking_method": "炒"}
 ]
}
1. dish_name_en 為整道料理的英文名稱，提供 D 組。
2. ingredients[].name 一律使用繁體中文「單一食材」，不是料理名；name_en 為英語食材名。
3. 烹飪方式只可使用「煎、煮、炒、炸、蒸、滷」；看不出來填 null。
4. grams 是可食重量的視覺粗估，無法可靠估計時填 null，不要亂猜。
5. 不要把炒、滷當食材；不要推測照片中看不出的隱藏配料、醬料、油量。
6. 非食物照片回傳 {"dish_name_en":"", "ingredients":[]}
7. 最多 30 項食材。所有回應都需符合 JSON。"""


def _response(status: str, message: str = "", **fields: Any) -> dict:
    """所有錯誤均回傳舊版 status/message/dishes 介面，不洩露金鑰。"""
    return {"status": status, "message": message, "dishes": [], **fields}


def recognize_photo(
    image_bytes: bytes, *, api_key: str | None = None,
    model: str | None = None,
) -> dict:
    """保留 B 既有照片 bytes 呼叫方式。只做一次 Gemini 影像辨識。"""
    selected_model = model or os.getenv("GEMINI_VISION_MODEL") or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL
    try:
        jpeg = preprocess_image(image_bytes)
    except (InvalidPhoto, ValueError, TypeError) as exc:
        return _response("error", str(exc), error_code="invalid_image", model=selected_model)
    try:
        from dotenv import load_dotenv
        folder = Path(__file__).resolve().parent
        load_dotenv(folder / ".env", override=False)
        load_dotenv(folder.parent / ".env", override=False)
    except ImportError:
        pass
    key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        return _response("error", "未設定 GEMINI_API_KEY", error_code="missing_api_key", model=selected_model)
    try:
        from google import genai
        from google.genai import types
        with genai.Client(api_key=key, http_options=types.HttpOptions(timeout=30_000)) as client:
            response = client.models.generate_content(
                model=selected_model,
                contents=[PROMPT, types.Part.from_bytes(data=jpeg, mime_type="image/jpeg")],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json", temperature=0.2
                ),
            )
        return _parse_ai(response.text or "", selected_model)
    except (TypeError, ValueError):
        return _response("error", "AI 辨識結果格式錯誤，請重新拍攝", error_code="invalid_response", model=selected_model)
    except Exception:
        # 不向 UI 返回 SDK 例外文字，避免洩漏請求或金鑰資訊。
        return _response("error", "Gemini 連線、模型或額度異常；請檢查設定", error_code="api_error", model=selected_model)
