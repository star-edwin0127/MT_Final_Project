"""可直接執行的交接範例；以下是範例數字，不是照片辨識結果。"""

import json

from member_b import build_meal


if __name__ == "__main__":
    # 組員把這份清單換成使用者已確認的食物即可。
    foods = [
        {"name": "Egg", "grams": 60},
        {"name": "Pork", "grams": 100},
        {"name": "Chicken", "grams": 200},
    ]
    meal = build_meal(foods)
    print(json.dumps(meal, indent=2))
    print(f"Total weight: {meal['total_grams']} g")
