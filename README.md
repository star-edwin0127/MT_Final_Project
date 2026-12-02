# MT_Final_Project — CarePlate（食在安心）
飲食app

## 📌 D：個人化飲食建議與語音朗讀模組（組員 D：江鯉庭）
* **工作**：根據長者健康資料（病史／過敏原）與餐點內容（菜色、份量、每日營養攝取），即時產生紅黃綠燈禁忌提醒、肌少症防線建議與親切自然語音朗讀。
* **技術**：`Python`、`Rule-Based Algorithm`（臨床安全護欄＋離線決策樹）、`Google Gemini API`（即時結構化營養醫學推論）、`Edge-TTS`（台灣口音語音合成）、`Streamlit`

---

## ✨ 核心架構（真實世界雙軌融合）
1. **主引擎 — Gemini API 即時結構化判斷**（`gemini-3.5-flash-lite`，約 2 秒內回應）：
   * **非寫死食物清單**：支援任意真實世界菜色與份量（例如「滷肉飯 半碗」vs.「2 大碗」），就算僅有純菜名、未提供精確營養數值，也能即時依份量估算熱量/鈉量與紅黃綠燈風險。
   * 支援高血壓、痛風、糖尿病、慢性腎臟病、高血脂以及任意自訂病史/過敏原（例如「對蝦蟹過敏」）。
2. **安全底線 — 本機臨床安全護欄 ＋ 離線規則備案**：
   * 若組員 C 提供精確數值（熱量、鈉、鉀、糖、蛋白質、普林），本機臨床規則保證硬性紅線 100% 不漏判。
   * 無網路或關閉 AI 時，自動無縫降級至本機規則引擎，確保競賽現場 Demo 零當機。
3. **高齡友善自然語音合成（Edge-TTS）**：
   * 採用台灣柔和音色（預設 `zh-TW-HsiaoYuNeural`），搭配台灣家常口語短句停頓與 TTS 破音字過濾，並支援 0.80x～1.05x 語速調校（含 0.85x 高齡慢速模式）。

---

## 📁 檔案清單
| 檔案 | 說明 |
| :--- | :--- |
| `dietary_advisor.py` | **核心模組**（供組員 A / E 直接 `import` 整合） |
| `demo_app.py` | **Streamlit 互動測試台**（支援自由編輯菜色＋份量、自訂病史、即時試聽與語速調校） |
| `test_demo.py` | **自動化驗證腳本**（5 組完整實測：結構化輸入、純菜名即時判斷、自訂過敏原、綠燈餐、離線備案） |
| `requirements.txt` | Python 相依套件清單 |
| `.env.example` | 環境變數設定範本（請複製為 `.env` 並填入 `GEMINI_API_KEY`） |
| `.gitignore` | 避免 `.env` 真實金鑰與暫存音檔被誤傳 |

---

## 🚀 快速啟動與測試

### 1. 安裝套件與設定金鑰
```bash
pip install -r requirements.txt
# 將 .env.example 複製為 .env，並填入 GEMINI_API_KEY
```

### 2. 執行自動化測試
```bash
python test_demo.py
```

### 3. 啟動互動測試網頁
```bash
python -m streamlit run demo_app.py --browser.gatherUsageStats false
```

---

## 🔗 給組員 A / B / C / E 的串接範例
```python
from dietary_advisor import DietaryAdvisor

advisor = DietaryAdvisor(use_ai=True)

# 方式一：串接組員 B（菜色＋份量）與組員 C（精確營養數值）
result = advisor.evaluate_meal(
    elderly_profile={"name": "王阿公", "conditions": ["高血壓", "痛風"]},
    meal_data={
        "total_calories": 720,
        "total_sodium": 1250,
        "total_potassium": 520,
        "total_sugar": 8.0,
        "total_protein": 24.0,
        "dishes": [
            {"name": "老母雞燉筍乾肉湯", "portion": "1大碗", "sodium": 650, "purine": "高"},
            {"name": "清炒高麗菜", "portion": "1盤", "sodium": 200, "purine": "低"},
        ],
    },
)

# 方式二：僅有組員 B 辨識出的菜名與份量（Gemini 自動依份量即時估算營養與風險）
result_quick = advisor.evaluate_meal(
    elderly_profile={"name": "陳奶奶", "conditions": ["慢性腎臟病"]},
    meal_data={
        "dishes": [
            {"name": "楊桃汁", "portion": "1杯"},
            {"name": "香蕉", "portion": "1根"},
            {"name": "清蒸高麗菜", "portion": "1盤"},
        ]
    },
)

# 合成語音檔（.mp3）
audio_path = advisor.generate_voice(result["speech_text"], "output_advice.mp3")
```

### 回傳欄位說明 (`result`)
* `overall_level`：`"red"` / `"yellow"` / `"green"`
* `overall_status`：大字體顯示用標題（如 `"🔴 紅燈（請注意急性禁忌）"`）
* `status_color`：十六進位色碼（`#E53E3E` / `#DD6B20` / `#38A169`）
* `dish_assessments`：逐道菜評估清單 `[{"name": ..., "level": ..., "reason": ...}]`
* `alerts` / `cautions` / `praises`：紅 / 黃 / 綠燈建議清單
* `sarcopenia_note`：高齡肌少症熱量與蛋白質防線提醒
* `speech_text`：可直接送入 `generate_voice()` 的自然台灣口語朗讀稿
* `engine_used`：實際使用之推論引擎名稱
