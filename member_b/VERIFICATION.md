# Member B 驗證紀錄

驗證日期：2026-12-08  
驗證環境：Linux、Python 3.12。所有檢查均針對 member_b/，沒有修改其他組員的模組。

## 已通過

| 檢查 | 結果 |
|---|---|
| 全部 pytest 測試，包含實際 D 模組的離線串接 | **215 passed，1 warning，13.76 秒** |
| 影像前處理及 AI 呼叫介面 | 99 個案例通過 |
| 資料驗證、重量加總及 C／D 格式轉換 | 95 個案例通過 |
| 實際 D 模組介面相容性 | 1 個案例通過 |
| Streamlit AppTest 互動流程 | 20 個案例通過 |
| 全部 Python 檔案語法編譯 | 通過 |
| 命令列辨識入口缺少金鑰 | 正確回傳 missing_api_key，exit code 1，沒有假辨識結果 |
| Streamlit 程式啟動 | 伺服器成功啟動 |
| 原本 B 分支 README | 與下載的基準版本逐字一致 |
| README 的兩份交接 JSON 範例 | 與實際轉接函式輸出一致，總重量為 360 g |
| 主程式更名為 food_recognition.py 後的介面回歸 | **20 passed，1 warning，9.53 秒**；README、Windows 啟動檔與測試入口皆已同步更新 |

測試範圍包含：

- 圖片格式、破損資料、尺寸／檔案大小限制、EXIF 方向、旋轉、裁切、亮度、輸出中繼資料移除。
- Google SDK 的真實請求序列化與模擬 HTTP 回應，包含 JPEG、JSON schema、回傳解析及 client 生命週期。
- 缺少／無效金鑰、逾時、網路錯誤、額度、服務錯誤、空回應、格式錯誤及無食物結果。
- AI 粗估公克數的結構驗證、未知估重保留 null、拒絕無效或非數字重量、拒絕同名重複候選。
- 食物名稱與份量驗證、缺少公克數時禁止確認／匯出、重量來源保留、總重量的十進位加總與數值溢位檢查。
- 使用者指定的例子：蛋 60 g、豬肉 100 g、雞肉 200 g，輸出 total_grams=360；修改豬肉為 150 g 後重新確認，總重更新為 410 g。
- 實際 Streamlit 元件的拍照／上傳資料傳遞、AI 估重預填、重量修改來源標記、手動輸入、增刪菜色、修改後重新確認、換照片或調整後清除舊結果。缺重時不會顯示不完整的總重量。

## D 模組驗證方式

使用 D_江鯉庭 分支的 dietary_advisor.py，參考 commit：

fcc8c8fd7dda9cf4060a9616f383b35010c13314

測試使用 DietaryAdvisor(use_ai=False)，並阻擋網路、語音服務與 .env 讀取。確認 D 能接受 B 匯出的食物名稱、份量、克數及額外的重量來源／總重量欄位，回傳對應菜色結果，且沒有修改傳入資料。

這項測試驗證的是程式介面，不代表 D 的醫療／營養判斷經過驗證。

重跑全部測試：

~~~bash
python -m pytest member_b/tests -q
~~~

若要包含實際 D 模組，另外安裝 edge-tts 並設定 D_ADVISOR_PATH；未提供時，這一項會明確標記為 skipped，其餘測試仍會執行。

## 尚未驗證

1. **真實 Gemini 餐點辨識與照片估重。** 本次環境沒有 GEMINI_API_KEY／GOOGLE_API_KEY。已驗證 SDK 請求格式與成功／失敗處理，尚未驗證實際服務回覆、費用、延遲、辨識準確率或估重誤差。測試中的 60／100／200 g 是固定測試資料，不是實際照片辨識成果。
2. **實體手機相機、手機／桌面視覺排版與 Windows 啟動腳本。** 已用 Streamlit AppTest 驗證元件與資料流程。獨立雲端瀏覽器無法連到工作區的 localhost 測試伺服器，因此沒有宣稱已完成真實瀏覽器截圖或硬體相機測試。
3. **C 的實際 nutrition.py 串接。** 當時能查看的 C 分支只有 README。輸出格式依 main 的營養模組文件實作，待 C 提供程式後再由 E 組員驗證。

## 測試套件版本

| 套件 | 實際版本 |
|---|---|
| Streamlit | 1.68.0 |
| OpenCV headless | 4.14.0.94 |
| Pillow | 12.3.0 |
| NumPy | 2.3.5 |
| Pydantic | 2.13.4 |
| Google GenAI | 1.75.0 |
| HTTPX | 0.28.1 |
| python-dotenv | 1.2.2 |
| pytest | 9.2.0 |
| edge-tts（僅 D 相容性測試使用） | 7.4.2 |

唯一警告來自環境既有 anyio pytest plugin 對 pytest 10 的棄用預告；本次使用 pytest 9.2.0，未造成測試失敗。
