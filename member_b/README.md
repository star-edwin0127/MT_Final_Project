# B 組員：中文食材交接、英文畫面顯示

```python
from member_b import recognize_food, build_meal
```

**交給 C 的 `name` 是中文；畫面顯示 `display_name` 英文。** 克數用 `grams`，整餐總重用 `total_grams`。組員不需要另外呼叫翻譯 API。

## 1. 確認食材與重量後建立餐點

以下是手動範例，不是照片辨識成果：

```python
meal = build_meal([
    {"name": "Egg", "grams": 60},
    {"name": "Pork", "grams": 100},
    {"name": "Chicken", "grams": 200},
])

# 畫面只顯示英文；傳給 C 時直接使用 meal。
for food in meal["dishes"]:
    print(f"{food['display_name']} {food['grams']} g")
print(f"Total weight: {meal['total_grams']} g")  # 360 g
```

交接資料：

```json
{
  "dishes": [
    {"name": "蛋", "display_name": "Egg", "grams": 60, "weight_source": "user_entered"},
    {"name": "豬肉", "display_name": "Pork", "grams": 100, "weight_source": "user_entered"},
    {"name": "雞肉", "display_name": "Chicken", "grams": 200, "weight_source": "user_entered"}
  ],
  "total_grams": 360,
  "unit": "g",
  "source": "member_b",
  "confirmed": true
}
```

每項都要有名稱及大於 0 的數字 `grams`；缺重、NaN、無限大或 `"60g"` 字串會拋出英文 `ValueError`。保留 AI 估重時傳入 `weight_source="ai_estimate"`，並呼叫 `build_meal(foods, source="ai_confirmed")`；使用者自行輸入或修改重量用 `user_entered`。確認不代表已經秤重。

常見英文名稱會轉為中文，例如 Egg → 蛋、Pork → 豬肉、Chicken → 雞肉。未收錄的食材需提供 `name_zh`，例如 `{"name": "Zucchini", "name_zh": "櫛瓜", "grams": 80}`；中文輸入也可以搭配英文 `display_name`。不會另猜食材種類或自動選肉類部位。

## 2. 從照片取得雙語候選

```python
from pathlib import Path

result = recognize_food(Path("meal.jpg").read_bytes())
if result["status"] in ("ok", "uncertain"):
    candidates = result["dishes"]  # 顯示並讓使用者確認、修改
else:
    print(result["message"])
```

輸入為圖片 `bytes`，回傳一般 Python `dict`。辨識候選的 `name` 保留英文，`name_zh` 提供中文，`estimated_grams` 是未確認的估重；確認交接後才由 `build_meal` 輸出中文 `name` 與英文 `display_name`。辨識只呼叫一次 AI，不需再翻譯一次。

`ok`／`uncertain` 都需要人工確認；缺少的中文名稱或重量要補填。`no_food`／`error` 請顯示 `message`，換照片或手動輸入。無效圖片回傳 `error_code="invalid_image"`。

名稱用單一食材，不用料理名。`Scrambled eggs` 會整理成 Egg／蛋；`Chicken breast` 會保留雞胸肉的細分。混合料理需要逐項確認食材與重量，不會把整盤重量分配給單一食材，也不猜看不見的油、糖、醬料。

## 3. C 組員直接接收

```python
from nutrition import build_meal_data_from_b

nutrition = build_meal_data_from_b(meal)
# C 使用中文查表，前端仍使用英文 display_name。
for food in nutrition["dishes"]:
    print(food["display_name"])
```

先依 C 的 README 建立 `food.db`（需要 pandas）：`python build_db.py`。

### 資料庫品項需要精確對應時

「蛋」「豬肉」「雞肉」是中文食材泛稱，C 的正式資料庫還會區分生熟、部位與加工方式。新的雙語輸入只做精確比對；沒有符合品項時，C 回傳 `not_found`／`is_partial`，預設營養總量為 `None`，不會誤選蛋麵、肉脯或雞肉酥。

使用者確認實際品項後，可加 `database_name`。**下例只適用於已確認是水煮蛋的情況，不是所有 Egg 的預設對照：**

```python
meal = build_meal([
    {"name": "Egg", "grams": 60, "database_name": "雞水煮蛋"},
])
nutrition = build_meal_data_from_b(meal)
# C 收到 name="蛋"，以 database_name="雞水煮蛋" 精確查表。
# 畫面顯示 display_name="Egg"，個別重量仍是 60 g。
```

`database_name` 必須是使用者或整合同學確認的資料庫正式名稱；不會依英文泛稱自動猜生重、熟重或部位。名稱修改後請重新確認中文及資料庫對應。顯示整餐總重量時保留 B 的 `meal["total_grams"]`，C 的營養結果不取代這份重量資料。

`confirm_dishes`、`to_dietary_meal_data`、`to_nutrition_input` 仍保留在 `member_b.integration`。這一版的名稱語意有調整：**既有畫面讀取 `name` 的地方，請改讀 `display_name`。**

## 4. 安裝與啟動

取得完整 `member_b/` 資料夾，在專案根目錄執行；建議 Python 3.12 與自己的虛擬環境：

```bash
python -m pip install -r member_b/requirements.txt
python -m streamlit run member_b/food_recognition.py
```

Windows 可連按兩下 `member_b/start_windows.bat`。介面文字與最終食材顯示為英文；中文交接欄位供確認與資料庫串接。

複製 `member_b/.env.example` 為 `member_b/.env` 並填入 `GEMINI_API_KEY`。介面與 `check_live.py` 會讀取它；直接呼叫 `recognize_food` 時請設定環境變數，或傳入 `api_key=...`。可用 `model=...` 指定模型。不要提交真實金鑰。

不需金鑰的交接範例：`python -m member_b.example`。

## 5. 測試與限制

```bash
python -m pip install -r member_b/requirements-dev.txt
python -m pytest member_b/tests -q
```

實際測試紀錄見 [VERIFICATION.md](VERIFICATION.md)。真實 Gemini 辨識與照片估重仍需實測；照片不能保證精確重量或隱藏配料。營養查表仍需選對生熟及食材品項，本模組不自行計算營養或提供醫療建議。
