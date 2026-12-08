"""將使用者確認的餐點分別交給 C（中文食材）與 D（英文料理名）。"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from .cooking_methods import build_chinese_meal

_CHINESE = re.compile(r"[\u3400-\u9fff]")

def build_team_outputs(
    dish_name_en: str,
    ingredients: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """保留 C 舊欄位 name/grams/total_grams，另附 cooking_method。

    D 只接收 dish_name，例如 Shrimp Fried Rice。
    """
    if not isinstance(dish_name_en, str) or not dish_name_en.strip():
        raise ValueError("請提供英文料理名稱")
    english_name = " ".join(dish_name_en.split())
    if len(english_name) > 120 or _CHINESE.search(english_name):
        raise ValueError("D 的 dish_name 必須是英文料理名稱")
    for_c = build_chinese_meal(ingredients)
    if any(not _CHINESE.search(item["name"]) for item in for_c["dishes"]):
        raise ValueError("C 的食材名稱必須是中文")
    return {
        "for_c": for_c,
        "for_d": {"dish_name": english_name},
    }

def build_from_ai_result(ai_result: Mapping[str, Any]) -> dict[str, Any]:
    """先經使用者確認 AI 草稿後，再呼叫此函式。"""
    if not isinstance(ai_result, Mapping):
        raise ValueError("辨識結果必須是 dict")
    return build_team_outputs(
        dish_name_en=ai_result.get("dish_name_en"),
        ingredients=ai_result.get("ingredients", []),
    )
