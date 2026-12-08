# MT_Final_Project
飲食app
C:營養分析
工作:建立食物營養資料庫、計算熱量及各項營養素
技術（AI提供）:Python , CSV / SQLite
# 營養分析模組（nutrition_module）

## 快速開始
```bash
pip install pandas
# 1. 把食藥署 CSV 放到 data/food_raw.csv（沒有的話會用示範資料）
python build_db.py
python test_integration.py
```

## 檔案
| 檔案 | 用途 |
|---|---|
| build_db.py | 食藥署 CSV → food.db（SQLite） |
| nutrition.py | 查詢、計算、轉接介面 |

## 給組員的函式
```python
from nutrition import build_meal_data, calc_meal, analyze_dish, search_food

# 輸入：B 拆好的食材清單
items = [{"name": "白米飯", "portion": "160g"}, {"name": "豬肉(五花肉)", "portion": "50g"}]

# 組員 D（建議引擎）：
result = DietaryAdvisor().evaluate_meal(profile, build_meal_data(items))

# 過敏組員：analyze_dish("白米飯")["ingredients"] -> 資料庫中的正式食材名稱
```
單位：熱量 kcal；蛋白質/脂肪/碳水/纖維/糖 g；鈉/鉀/鈣/磷 mg。
資料來源：衛生福利部食品藥物管理署「台灣食品成分資料庫」。

單位：熱量 kcal；蛋白質/脂肪/碳水/纖維/糖 g；鈉/鉀/鈣/磷 mg。 資料來源：衛生福利部食品藥物管理署「台灣食品成分資料庫」。
