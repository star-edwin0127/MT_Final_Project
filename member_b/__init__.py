"""B 組唯一對外入口。保留組員已串好的舊函式名稱與回傳欄位。"""
from __future__ import annotations

from .integration import build_meal as _legacy_build_meal

__all__ = ["recognize_food", "build_meal"]


def recognize_food(
    image_bytes: bytes, *, api_key: str | None = None, model: str | None = None,
) -> dict:
    """照片 bytes → 舊版 status / dishes，新增料理英文名和烹飪方式。"""
    from .b_vision import recognize_photo
    return recognize_photo(image_bytes, api_key=api_key, model=model)


def build_meal(foods: list[dict], *, source: str = "manual") -> dict:
    """不改變舊的 C 資料格式，只補上各食材烹飪方式。"""
    result = _legacy_build_meal(foods, source=source)
    for original, row in zip(foods, result["dishes"]):
        if original.get("cooking_method") is not None:
            from .cooking_methods import _normalize_method
            row["cooking_method"] = _normalize_method(original["cooking_method"])
    return result
