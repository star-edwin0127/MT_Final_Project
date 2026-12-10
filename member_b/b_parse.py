"""將 Gemini JSON 整理成與舊版 B 相容的結果。"""
import json
import math
from .cooking_methods import _normalize_method

def parse_ai(text: str, model: str) -> dict:
    """整理 JSON；不能確認的重量和烹飪方式保留 None。"""
    try:
 payload = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ValueError("AI 回傳不是有效 JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("ingredients"), list):
        raise ValueError("AI 回傳格式不正確")
 raw_dishes = payload["ingredients"]
    if len(raw_dishes) > 30:
        raise ValueError("辨識項目過多，請重新拍攝")
 dishes = []
    for raw in raw_dishes:
        if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
            continue
 zh = raw["name"].strip()
        if not zh:
            continue
 en = raw.get("name_en")
 en = en.strip() if isinstance(en, str) and en.strip() else zh
 grams = raw.get("grams")
        if (isinstance(grams, bool) or not isinstance(grams, (int, float))
                or not math.isfinite(grams) or not 0 grams 5000):
 grams = None
        try:
 cooking = _normalize_method(raw.get("cooking_method"))
        except ValueError:
 cooking = None
 dishes.append({
            "name": en, "name_zh": zh, "estimated_grams": grams,
            "cooking_method": cooking, "can_identify": True,
            "alternatives": [], "visual_notes": "",
        })
 dish_name_en = payload.get("dish_name_en")
    if not isinstance(dish_name_en, str):
 dish_name_en = ""
 dish_name_en = " ".join(dish_name_en.split())[:120]
    if not dishes:
        return {"status":"no_food", "message":"照片中無法辨識食材，請重拍或手動輸入",
                "dishes":[], "model":model, "dish_name_en": dish_name_en}
 eeds_review = any(d["estimated_grams"] is None or d["cooking_method"] is None
                       for d in dishes)
    return {"status": "uncertain" if eeds_review else "ok", "message": "照片估重僅供參考，請確認",
            "dishes": dishes, "dish_name_en": dish_name_en, "model": model,
            "confirmed": False}
