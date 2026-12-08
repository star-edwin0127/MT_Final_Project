"""
整合測試：python test_integration.py
1) 測自己的計算  2) 測餵給組員 D 的 dietary_advisor.py（檔案在同資料夾時才會執行）
"""
import os
from nutrition import calc_meal, build_meal_data, search_food, analyze_dish

# B 的輸出格式：食材 + 份量字串
b_output = [{"name": "白米飯", "portion": "160g"},
            {"name": "鹹鴨蛋", "portion": "30g"},
            {"name": "苦瓜", "portion": "100 公克"}]

print("搜尋『飯』：", search_food("飯"))
m = calc_meal(b_output)
print("總量：", m["total"])
assert not m["not_found"]
assert abs(analyze_dish("白米飯", 200)["nutrients"]["calories"] - 366) < 1   # 183*2（示範資料）

# 份量解析不出來 -> 用預設份量並標記
md = build_meal_data([{"name": "高麗菜", "portion": "半碗"}])
assert md["has_estimated_portion"] and md["total_sodium"] is not None

# 查不到食材 -> total 應為 None，交給 D 的 AI 估算
md = build_meal_data([{"name": "白米飯", "portion": "160g"}, {"name": "不存在的食材", "portion": "50g"}])
assert md["total_sodium"] is None and md["is_partial"] and md["not_found"] == ["不存在的食材"]

md_ok = build_meal_data(b_output)
print("meal_data 範例：", {k: v for k, v in md_ok.items() if k != "detail"})

# ---- 串接組員 D ----
if os.path.exists("dietary_advisor.py"):
    from dietary_advisor import DietaryAdvisor
    advisor = DietaryAdvisor(use_ai=False)          # 先關 AI，離線測試
    cases = [
        ("王阿公", ["高血壓"], b_output),
        ("李阿嬤", ["糖尿病"], [{"name": "珍珠奶茶", "portion": "500g"}]),
        ("陳阿公", ["痛風"], [{"name": "豬肉(五花肉)", "portion": "100g"}]),
    ]
    for name, conds, items in cases:
        res = advisor.evaluate_meal({"name": name, "conditions": conds}, build_meal_data(items))
        print(f"\n{name} {conds}\n -> {res['overall_status']} | {res['engine_used']}")
        for a in res["alerts"]:
            print("   紅:", a)
        for c in res["cautions"]:
            print("   黃:", c)
else:
    print("\n（找不到 dietary_advisor.py，略過串接測試。請把組員 D 的檔案放進同資料夾）")
print("\n測試完成")
