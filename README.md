# MT_Final_Project
飲食app
C:營養分析
工作:建立食物營養資料庫、計算熱量及各項營養素
技術（AI提供）:Python , CSV / SQLite
營養分析模組（nutrition_module）
快速開始
bash
pip install pandas matplotlib
# 1. 把食藥署 CSV 放到 data/food_raw.csv（沒有的話會用示範資料）
python build_db.py
python test_integration.py
檔案
檔案	用途
build_db.py	CSV → food.db（SQLite）
nutrition.py	查詢、計算、轉接介面
data/dish_alias.csv	菜名 → 食材組成（辨識出的菜名要在這裡有對應）
data/high_purine.csv	高普林關鍵字
test_integration.py	測試與串接組員 D
給組員的函式
python
from nutrition import build_meal_data, calc_meal, analyze_dish, check_limits, search_food

# 組員 D（建議引擎）：
meal_data = build_meal_data(["滷肉飯", ("清蒸鱸魚", 150)])
result = DietaryAdvisor().evaluate_meal(profile, meal_data)

# 過敏組員：analyze_dish("滷肉飯")["ingredients"] -> 食材名稱清單
# 介面組員：check_limits(total, conditions) -> {營養素: 占每日上限%}；plot_meal() 產生圖

輸入格式："菜名"、("菜名", 克數)、{"name":..., "grams":...}、{"name":..., "portion":"150g"}

單位：熱量 kcal；蛋白質/脂肪/碳水/纖維/糖 g；鈉/鉀/鈣/磷 mg。 資料來源：衛生福利部食品藥物管理署「台灣食品成分資料庫」。
