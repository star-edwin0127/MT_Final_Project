# B 組員：食材辨識與重量交接

```python
from member_b import recognize_food, build_meal
```

## 1. 照片交給 recognize_food

```python
from pathlib import Path

result = recognize_food(Path("meal.jpg").read_bytes())
if result["status"] in ("ok", "uncertain"):
    candidates = result["dishes"]  # 顯示在畫面，讓使用者確認或修改
else:
    print(result["message"])
```

輸入是圖片的 **bytes**，回傳是一般 Python `dict`；呼叫函式不會啟動 Streamlit。

- `ok`／`uncertain`：讀取 `dishes` 顯示候選，交給使用者確認或補填。
- `no_food`／`error`：顯示 `message`，讓使用者換照片或手動輸入。
- 每個候選包含英文**食材名** `name` 與 `estimated_grams`；估重是數字或 `None`，不是秤重結果。
- 無效圖片回傳 `status="error"`、`error_code="invalid_image"`。

## 2. 確認後交給 build_meal

以下是**手動範例數字**，不是照片辨識成果。實際整合時換成使用者已確認的食材名稱與重量。

```python
foods = [
    {"name": "Egg", "grams": 60},
    {"name": "Pork", "grams": 100},
    {"name": "Chicken", "grams": 200},
]
meal = build_meal(foods)
print(meal["dishes"])
print(meal["total_grams"])  # 360
```

每項都需要 `name` 與大於 0 的數字 `grams`。缺重、NaN、無限大或 `"60g"` 字串會拋出英文 `ValueError`；不會補 0 或輸出不完整的總重量。

保留 AI 估重時，該列加上 `"weight_source": "ai_estimate"`，確認後呼叫 `build_meal(foods, source="ai_confirmed")`。使用者輸入或修改重量則用 `user_entered`，這也是省略時的預設值；它不代表一定經過秤重。

`estimated_grams=None` 的項目需要先補填重量。食材名或重量改動後，請重新確認並再次呼叫 `build_meal`。

### 食材名稱方便直接查營養資料

`name` 放單一食材，不放料理名稱。常見單一食材別名會統一，例如 `Scrambled eggs` → `Egg`、`Grilled chicken` → `Chicken`；`Chicken breast`、`Brown rice` 這類有意義的細分名稱會保留。

混合料理如 `Egg fried rice`、`Chicken curry` 需要拆成各個食材，並逐項確認重量。程式不會把整盤炒飯的重量直接當成米飯重量，也不會自行猜各食材比例；無法分辨時請使用者補填。看不見的油、糖、醬料不會被補進結果。

名稱對照只涵蓋程式內列出的常見名稱；其他名稱不會自動翻譯或拆解，仍需人工確認。

重量是盤中食材的重量。營養組員仍需對應資料庫的生／熟狀態；名稱標準化不代表已驗證營養素數值。

## 3. 後續模組收到的資料

```json
{
  "dishes": [
    {"name": "Egg", "grams": 60, "weight_source": "user_entered"},
    {"name": "Pork", "grams": 100, "weight_source": "user_entered"},
    {"name": "Chicken", "grams": 200, "weight_source": "user_entered"}
  ],
  "total_grams": 360,
  "unit": "g",
  "source": "member_b",
  "confirmed": true
}
```

**整合同學主要讀兩個欄位：`meal["dishes"]` 與 `meal["total_grams"]`。** 總重量由程式加總；選填的 `portion` 會整理成與公克數一致的文字。

- **D 飲食建議**：將 `meal` 傳入 `DietaryAdvisor().evaluate_meal(profile, meal)`。
- **C 營養分析**：取出每項的 `name`、`grams`，組成清單交給 `build_meal_data`。
- 英文食材名與 C／D 資料庫或關鍵字的對應，需由整合同學確認；D 的離線介面測試不代表英文名稱的判斷效果已驗證。

舊有 `confirm_dishes`、`to_dietary_meal_data`、`to_nutrition_input` 仍保留在 `member_b.integration`，既有串接格式不變。

## 4. 安裝與啟動

**請複製完整的 `member_b/` 資料夾到共同專案，不能只複製 `food_recognition.py`。** 以下指令在專案根目錄執行；建議 Python 3.12，並使用自己的虛擬環境。

```bash
python -m pip install -r member_b/requirements.txt
python -m streamlit run member_b/food_recognition.py
```

Windows 可直接連按兩下 `member_b/start_windows.bat`；它會建立本模組的虛擬環境、安裝套件並啟動介面。畫面、提示及程式預設輸出使用英文。

### AI 金鑰

複製 `member_b/.env.example` 為 `member_b/.env`，填入自己的金鑰：

```dotenv
GEMINI_API_KEY=your_api_key
```

`food_recognition.py` 與 `check_live.py` 會讀取這份 `.env`；套件函式 **不會自動讀取 `.env`**。直接呼叫 `recognize_food` 時，請設定環境變數 `GEMINI_API_KEY`，或傳入 `api_key=...`。需要指定模型時可傳入 `model=...`。不要提交真實 `.env`。

### 先看交接範例，不需要金鑰

```bash
python -m member_b.example
```

這只會印出 Egg 60 g、Pork 100 g、Chicken 200 g 的範例 JSON，以及 `Total weight: 360 g`；沒有執行照片辨識。

## 5. 測試與限制

```bash
python -m pip install -r member_b/requirements-dev.txt
python -m pytest member_b/tests -q
```

實際執行的測試、D 模組驗證方式與尚未驗證的項目，請看 [VERIFICATION.md](VERIFICATION.md)。

照片辨識及估重需要可用的 Gemini 金鑰與網路；AI 結果仍要人工確認。照片無法保證精確重量或隱藏配料，若使用估重，總重量也含估值。沒有金鑰時可使用手動輸入；本模組不自行計算營養或提供醫療建議。
