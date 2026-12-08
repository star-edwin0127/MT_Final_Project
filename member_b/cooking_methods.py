"""六種中文烹飪方式與 C 組員需要的食材資料格式。"""
from __future__ import annotations

from math import isfinite
from typing import Any, Iterable, Mapping

COOKING_METHODS = ("煎", "煮", "炒", "炸", "蒸", "滷")
_ALIASES = {"魯": "滷", "水煮": "煮", "油炸": "炸", "清蒸": "蒸"}

def normalize_method(value: Any) -> str:
    """只能輸出六種烹飪方式；無法判斷時需由使用者確認。"""
    if not isinstance(value, str):
        raise ValueError("請選擇煎、煮、炒、炸、蒸、滷")
    value = _ALIASES.get(value.strip(), value.strip())
    if value not in COOKING_METHODS:
        raise ValueError("請選擇煎、煮、炒、炸、蒸、滷")
    return value

def _normalize_method(value: Any) -> str:
    """供已完成的模組沿用的相容入口。"""
    return normalize_method(value)

def build_chinese_meal(ingredients: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """輸出食材中文名稱、確認後的重量、烹飪方式及總重給 C。"""
    dishes: list[dict[str, Any]] = []
    for item in ingredients:
        if not isinstance(item, Mapping):
            raise ValueError("每項食材需為 dict")
        name = item.get("name")
        grams = item.get("grams")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("食材名稱不可空白")
        if (isinstance(grams, bool) or not isinstance(grams, (int, float))
                or not isfinite(grams) or grams ≤ 0 or grams > 5000):
            raise ValueError("每項重量需介於 0 與 5000 g 之間")
        dish = {
            "name": name.strip(),
            "grams": grams,
            "cooking_method": normalize_method(item.get("cooking_method")),
        }
        database_name = item.get("database_name")
        if database_name is not None:
            if not isinstance(database_name, str) or not database_name.strip():
                raise ValueError("database_name 格式不正確")
            dish["database_name"] = database_name.strip()
        dishes.append(dish)
    if not dishes:
        raise ValueError("至少需要一項食材")
    return {
        "dishes": dishes,
        "total_grams": round(sum(item["grams"] for item in dishes), 2),
        "unit": "g",
        "confirmed": True,
    }
