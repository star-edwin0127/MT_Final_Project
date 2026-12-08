# B 組員：拍照、影像處理與 AI 食物辨識

**負責人：411410051 金晴宇**  
**專案：CarePlate 食在安心 / MT_Final_Project**

這個資料夾完成「拍攝或上傳餐點照片 → 處理影像 → AI 辨識食物與粗估重量 → 人工確認名稱及公克數 → 計算總重量 → 交給營養分析或飲食建議模組」。

**本模組的交付重點：每一項食物都有名稱與數字型態的公克數，整份餐點另有總重量。** 例如「蛋 60 g、豬肉 100 g、雞肉 200 g」，總重量是 **360 g**。正式輸出格式見第 5 節；後續組員可以直接讀取 `dishes` 與 `total_grams`，不必解析顯示文字。

所有新增程式、設定範本及測試都放在 member_b/。前端同學可以呼叫這裡的 Python 函式，整合同學也可以先獨立啟動測試介面。這個模組不會自動修改其他組員的程式、資料庫或 Git 分支。

## 1. 這個版本可以做什麼？

| 功能 | 行為 |
|---|---|
| 拍照 | 使用 Streamlit 相機元件，取得使用者拍攝的照片 |
| 選擇照片 | 接受 JPG、JPEG、PNG、WebP |
| 影像前處理 | 校正 EXIF 方向、等比例縮圖、選擇性旋轉／裁切／亮度調整 |
| 圖片檢查 | 檢查檔案大小、像素數與解碼結果；提供模糊或光線不佳的提醒 |
| AI 辨識 | 按下辨識按鈕後，呼叫 Gemini 取得可見食物名稱與可估計的公克數 |
| 結果確認 | 修改食物名稱、增刪項目，確認或修正每一項重量 |
| 重量加總 | 由程式加總已確認的公克數，產生 total_grams，不採用 AI 自行回報的總數 |
| 資料匯出 | 確認後產生含各項重量與總重量的 meal_record.json，以及 C 組員可用的簡潔清單 |
| 手動輸入 | 沒有金鑰或服務暫時失敗時，仍能自行輸入菜色並確認 |

**AI 辨識必須有可用的 Gemini API 金鑰與網路。** 手動輸入會清楚標示來源，不會把範例資料或固定菜單冒充成 AI 辨識結果。

照片估重會標示為「AI 粗估，非秤重」。無法估計時保留空白，請使用者補填；任何食物缺少公克數時，不能匯出這份餐點。這樣後面的營養模組就不會收到缺重、0 g 占位值或把局部加總當成整餐總重量。

## 2. 第一次啟動

建議使用 **Python 3.12**。以下命令都在專案根目錄執行，也就是能看到 member_b 資料夾的位置。

### Windows：最方便的方式

1. 安裝 Python 3.12，確認能使用 Python Launcher 的 py 指令。
2. 連按兩下 member_b/start_windows.bat。
3. 程式會建立 member_b/.venv，安裝這個模組的套件，並啟動網頁。
4. 要啟用 AI，編輯 member_b/.env，填入自己的 GEMINI_API_KEY，重新啟動。

啟動腳本會從套件官方登錄站安裝 requirements.txt 中的套件。虛擬環境放在本模組內，不會替換組員其他環境的套件。

### Windows：手動執行

~~~powershell
py -3.12 -m venv member_b/.venv
.\member_b\.venv\Scripts\python.exe -m pip install -r member_b/requirements.txt
Copy-Item member_b/.env.example member_b/.env
notepad member_b/.env
.\member_b\.venv\Scripts\python.exe -m streamlit run member_b/food_recognition.py --browser.gatherUsageStats false
~~~

如果 member_b/.env 已存在，保留原檔即可，不要再次覆蓋。

### macOS / Linux

~~~bash
python3 -m venv member_b/.venv
member_b/.venv/bin/python -m pip install -r member_b/requirements.txt
cp -n member_b/.env.example member_b/.env
# 使用文字編輯器填入 member_b/.env
member_b/.venv/bin/python -m streamlit run member_b/food_recognition.py --browser.gatherUsageStats false
~~~

啟動後開啟終端顯示的網址，預設通常是 `http://localhost:8501`。結束時在終端按 Ctrl+C。

### 金鑰設定

member_b/.env 範例：

~~~dotenv
GEMINI_API_KEY=填入你自己的金鑰
GEMINI_VISION_MODEL=gemini-3.5-flash-lite
~~~

環境變數優先於 .env；程式不會覆蓋既有環境設定。模型也可以經由 FoodRecognizer(model=...) 指定。辨識模組同時接受 GOOGLE_API_KEY 作為備用金鑰變數。

金鑰取得方式請參考 [Google 官方 API key 說明](https://aistudio.google.com/docs/api-key)。.env 已列在本資料夾的 .gitignore，請只提交空白的 .env.example。

### 用手機拍照

在自己的電腦上使用 localhost，可以先用電腦相機驗證流程。若要讓手機開啟部署後的網頁並使用相機，應提供 HTTPS 網址；一般手機瀏覽器會限制不安全 HTTP 網址的相機權限。若相機權限未開啟，仍可改用「選照片」上傳手機已拍好的照片。

這個交付包含可執行的程式，沒有自動把服務部署到公開網站。

## 3. 操作流程

1. 選擇「拍照」、「選照片」或「手動填寫」。
2. 讓整份餐點出現在照片內，先查看預覽。
3. 有需要再調整旋轉、亮度或裁切；裁切後確認沒有切掉食物。
4. 按下「開始 AI 辨識」。只有這個動作會送出照片進行辨識。
5. 檢查 AI 提出的食物名稱與粗估重量。可以修改、移除，也可以補上漏掉的食物。
6. 確認每一項的公克數；有秤重結果時，請以實測值修正。AI 無法估計的項目需要自行補填。份量文字仍可選填，但不能代替數字重量。
7. 按下「確認這份餐點」，查看每項重量與整餐總重量，再下載串接用 JSON。

換照片、修改影像處理選項或更動菜色後，先前的確認狀態會失效，必須再次確認，避免把舊資料送到下一個模組。

## 4. 程式架構與閱讀順序

| 檔案 | 負責什麼 |
|---|---|
| food_recognition.py | 主程式：拍照／上傳介面、操作流程與目前使用者的狀態 |
| preprocessing.py | 圖片驗證、方向校正、OpenCV 影像前處理 |
| models.py | AI 候選食物、估計公克數與辨識結果的資料結構 |
| recognition.py | Gemini 呼叫、結構化回應驗證與錯誤分類 |
| integration.py | 人工確認資料驗證、總重量計算，以及 C／D 模組格式轉換 |
| check_live.py | 從命令列對一張照片進行一次真實辨識 |
| tests/ | 影像、模型回應、資料轉接與介面流程測試 |
| requirements.txt | 執行套件 |
| requirements-dev.txt | 執行套件加上測試工具 |
| .env.example | 不含真實金鑰的設定範本 |
| VERIFICATION.md | 本次實際執行的檢查與尚未驗證的項目 |

建議先看 integration.py 理解交付格式，再看 preprocessing.py 和 recognition.py，最後看 food_recognition.py 的畫面與狀態管理。

## 5. 給前端與系統整合同學

### A. 呼叫影像前處理與辨識

~~~python
from member_b.preprocessing import prepare_image, ImageValidationError
from member_b.recognition import FoodRecognizer

# uploaded_file 可以是 Streamlit 的拍照或上傳結果。
try:
    image = prepare_image(
        uploaded_file.getvalue(),
        max_dimension=1280,
        enhance_brightness=False,
        rotation=0,
        crop=None,
    )
except ImageValidationError as error:
    # 顯示可理解的提示，讓使用者換圖或重新拍攝。
    print(str(error))
else:
    # 這一步會呼叫外部辨識服務；請放在明確的按鈕操作內。
    result = FoodRecognizer().recognize(image)
    print(result.model_dump())
~~~

prepare_image 的 crop 是相對於已校正／旋轉圖片的 0～1 座標：
左、上、右、下。None 表示保留全圖。預設長邊不超過 1280 像素，檔案上限 10 MiB、解碼前像素上限 2000 萬。

辨識回傳的 status：

| status | 代表什麼 | 介面接下來做什麼 |
|---|---|---|
| ok | 有可供使用者檢查的食物候選 | 顯示名稱與可用估重，要求確認 |
| uncertain | 有不確定性，需要使用者補充或修正 | 提醒確認或重新拍攝 |
| no_food | 模型沒有找到可辨識食物 | 請使用者換照片或手動輸入 |
| error | 設定、網路、服務或回應格式有問題 | 顯示 message，依 retryable 決定是否提供重試 |

成功候選的示意格式如下。這是介面範例，不是實際照片的辨識結果：

~~~json
{
  "status": "ok",
  "dishes": [
    {
      "name": "蛋",
      "estimated_grams": 60,
      "alternatives": [],
      "visual_notes": "盤中可見一份蛋"
    }
  ],
  "requires_confirmation": true
}
~~~

完整結果另含 message、model、provider、error_code 和 retryable。請依欄位取值，不要解析整段顯示文字。

`estimated_grams` 是 AI 對照片的粗估，可能為 `null`，不能視為秤重結果。前端可先填入編輯欄，讓使用者確認或修正。辨識指令要求只列可見且可分辨的食物，不同時列出整道料理與其拆出的食材，以免重複計重；混合料理的隱藏配料不會要求模型自行補齊。

### B. 先確認，再產生可串接的資料

~~~python
from member_b.integration import (
    confirm_dishes,
    to_dietary_meal_data,
    to_nutrition_input,
)

# 必須在使用者檢查並確認畫面後呼叫。
# 範例數值為示意，並非真實照片的辨識結果。
confirmed = confirm_dishes(
    [
        {"name": "蛋", "grams": 60, "weight_source": "user_entered"},
        {"name": "豬肉", "grams": 100, "weight_source": "user_entered"},
        {"name": "雞肉", "grams": 200, "weight_source": "user_entered"},
    ],
    source="manual",
)

meal_data = to_dietary_meal_data(confirmed)
nutrition_input = to_nutrition_input(confirmed)

assert meal_data["total_grams"] == 360
# nutrition_input 可直接交給 C：
# [{"name": "蛋", "grams": 60}, {"name": "豬肉", "grams": 100},
#  {"name": "雞肉", "grams": 200}]
~~~

source 可為 ai_confirmed 或 manual。confirmed=True 是資料格式上的確認標記，真正的人工作業由呼叫端介面負責；其他模組應只在使用者確認後呼叫 confirm_dishes。

### 正式交接格式：meal_record.json

~~~json
{
  "dishes": [
    {"name": "蛋", "grams": 60, "weight_source": "user_entered"},
    {"name": "豬肉", "grams": 100, "weight_source": "user_entered"},
    {"name": "雞肉", "grams": 200, "weight_source": "user_entered"}
  ],
  "total_grams": 360,
  "unit": "g",
  "source": "member_b",
  "confirmed": true
}
~~~

| 欄位 | 型態 | 後續模組怎麼使用 |
|---|---|---|
| dishes | 物件清單 | 逐項讀取要查詢營養的食物 |
| dishes[].name | 字串 | 已確認的食物名稱，例如「蛋」 |
| dishes[].grams | 正數 | 公克數，例如 60；不是「60g」字串，也不會缺少 |
| dishes[].weight_source | 字串 | ai_estimate 表示沿用 AI 粗估；user_entered 表示使用者輸入或修正 |
| dishes[].portion | 字串，可省略 | 選填份量文字；有填時會整理為與公克數一致的描述 |
| total_grams | 正數 | 本清單全部食物的重量總和，由程式計算 |
| unit | 字串 | 固定為 g |
| source | 字串 | 固定為 member_b，方便整合時辨認輸出模組 |
| confirmed | 布林 | 固定為 true，表示已完成此介面的確認步驟 |

重量來源是資料由來，**user_entered 不代表一定經過電子秤測量**。使用者沿用 AI 的數字時，保留 ai_estimate；修改公克數後改為 user_entered。修改食物名稱不會把 AI 估重自動改成實測值。

`confirm_dishes` 會拒絕缺少重量、0、負數、NaN、Infinity、布林值，以及「60g」或「60」這類數字字串。畫面會先將使用者輸入轉成數字，再驗證。總重量永遠依已確認的項目重新計算，不接受外部傳入的總數；確認後再改資料，也會於匯出時重新驗證。

#### 給 E 組員：最少需要讀取的程式

~~~python
import json

with open("meal_record.json", encoding="utf-8") as file:
    meal_data = json.load(file)

for food in meal_data["dishes"]:
    print(f'{food["name"]} {food["grams"]} g')

print(f'總重量：{meal_data["total_grams"]} g')
~~~

這段會顯示「蛋 60 g」、「豬肉 100 g」、「雞肉 200 g」及「總重量：360 g」。後續模組若修改項目或重量，應重新經過驗證與加總，避免保留舊的 total_grams。

### C. 串接江鯉庭的 D 模組

D 分支已提供 DietaryAdvisor.evaluate_meal(elderly_profile, meal_data)。你的輸出可直接放在第二個參數：

~~~python
from dietary_advisor import DietaryAdvisor

# profile 由使用者資料／前端模組提供，不傳入影像辨識服務。
advice = DietaryAdvisor().evaluate_meal(
    elderly_profile=profile,
    meal_data=meal_data,
)
~~~

這裡不複製或改寫 dietary_advisor.py；整合時由 E 組員將兩個模組放到共同專案。

D 接收到的就是上方 meal_record.json 的物件；各項公克數與總重量可保留給後續畫面或營養計算使用。本模組不在這裡自行填入熱量、蛋白質等營養數字。

### D. 串接呂慈玟的 C 模組

目前 main 的 README 記載 build_meal_data 支援菜名與克數。to_nutrition_input 只輸出這兩個必要欄位，讓 C 不必處理確認標記或重量來源：

~~~json
[
  {"name": "蛋", "grams": 60},
  {"name": "豬肉", "grams": 100},
  {"name": "雞肉", "grams": 200}
]
~~~

~~~python
from nutrition import build_meal_data

meal_with_nutrition = build_meal_data(nutrition_input)
advice = DietaryAdvisor().evaluate_meal(profile, meal_with_nutrition)
~~~

本次能查看的 C 分支只有 README，沒有 nutrition.py；這段依照目前文件定義介面，尚未對 C 的實際程式執行驗證。收到 C 的程式後，整合同學應補跑實際串接。

整合畫面若需要保留總重量，請讀取 B 的 meal_data["total_grams"]；營養查詢清單本身維持 list 格式。所有正式匯出的食物都一定有公克數，不會傳出缺重的項目或用 0 代表未知重量。

## 6. 測試

安裝測試工具並執行：

~~~bash
python -m pip install -r member_b/requirements-dev.txt
python -m pytest member_b/tests -q
~~~

Windows 若未啟用虛擬環境，請將 python 替換為：

~~~powershell
.\member_b\.venv\Scripts\python.exe -m pytest member_b/tests -q
~~~

自動測試不需要金鑰，也不會產生 API 費用。AI 回應只在測試內模擬，用來驗證正常結果、拒絕／無食物、格式錯誤、連線／服務失敗等程式行為；這不能代表真實餐點辨識準確率。

### 對真實照片驗證

填好 member_b/.env 後：

~~~bash
python -m member_b.check_live path/to/meal.jpg
~~~

這會發出一次真實 API 請求，輸出未確認的名稱與估重候選，不會直接呼叫 C／D 模組。請記錄模型、照片內容、候選名稱、粗估重量與人工確認結果；如果要評估估重誤差，需另外使用實際秤重作為比較。

### 選用：與 D 的實際模組做離線串接測試

安裝 D 模組所需的 edge-tts，設定 D_ADVISOR_PATH 指向其 dietary_advisor.py，再跑測試。這個驗證會關閉 AI 與語音網路呼叫：

~~~powershell
python -m pip install "edge-tts>=6.1,<8"
$env:D_ADVISOR_PATH = "C:\path\to\dietary_advisor.py"
python -m pytest member_b/tests/test_integration.py -q
~~~

## 7. 資料與功能邊界

- 按下 AI 辨識時，只傳送處理後的照片與辨識指令給 Gemini；不需要長者姓名、病史或用藥資料。
- 重新編碼後的 JPEG 不保留原始 EXIF 中的拍攝位置等中繼資料。
- 本模組不主動將照片、API 金鑰或辨識內容寫入持久檔案；照片與編輯資料保留在當次網頁工作階段。
- 食物名稱與照片估重都是候選，必須讓使用者確認；隱藏配料、過敏原與精確重量不能僅憑這份結果確定。總重量是已確認項目的加總，若其中有估值，總數也含估值。
- 裁切與亮度修正都是可選操作。不要為了讓圖片看起來漂亮而自動裁掉餐點。
- 本模組不提供診斷、不判定食物可否安全食用，也不自行生成熱量或營養素數字。
- 手動路徑能完成資料輸入和匯出；它不是離線 AI 辨識。

## 8. 常見問題

**網頁能開，但 AI 辨識不能用？**  
先查看是否已設定 member_b/.env 的 GEMINI_API_KEY。確認金鑰有該模型的存取權、網路正常，且 API 配額可用。畫面會顯示設定或服務錯誤，不會產生假結果。

**為什麼相機無法開啟？**  
先檢查瀏覽器相機權限；手機遠端連線請使用 HTTPS。也可以使用選照片功能。

**為什麼改完菜名又要確認一次？**  
避免把先前確認過的舊餐點誤送給營養或飲食建議模組。

**份量與克數都填了怎麼辦？**  
明確填寫的克數優先；轉接資料會將衝突的份量描述整理成一致重量。只有「半碗」而沒有重量時，請先補填公克數，才能確認與匯出。

**為什麼重量不能留白？**  
這個專案的後續模組需要逐項公克數與整餐總重量。無法估計時不會偷偷補 0，也不會把已填項目的小計當成總重量；請補填或移除不屬於這餐的項目。

**照片辨識出 60 g，代表實際就有 60 g 嗎？**  
不代表。照片估重沒有電子秤的測量資訊，畫面會標示 AI 粗估。需要實際重量時，請秤重後修正再確認。

**要如何移除這個功能？**  
尚未整合前，停用這個工作分支即可。整合後可移除 member_b/ 及呼叫它的入口；本模組不包含資料庫遷移。

## 9. 官方文件

- [Streamlit 相機輸入](https://docs.streamlit.io/develop/api-reference/widgets/st.camera_input)
- [Streamlit 檔案上傳](https://docs.streamlit.io/develop/api-reference/widgets/st.file_uploader)
- [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/)
- [Gemini 3.5 Flash-Lite 模型能力](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)

套件相依、模型能力與 API 格式依官方文件核對；本次實際測試結果以 VERIFICATION.md 為準。
