"""
CarePlate (食在安心) - 組員 D 核心模組：個人化飲食建議推論引擎與高齡聽力補償語音合成
檔案：dietary_advisor.py

核心架構（雙軌融合，適用真實世界任意菜色與慢性病）：
1. 【主引擎：Gemini API 即時結構化營養醫學推論】：
   - 支援任意真實世界菜色（不論是組員 B/C 傳入的完整營養 JSON，或僅有自由文字菜名清單）。
   - 透過 Pydantic Structured Output 強制回傳標準 JSON，即時針對每道菜與長者病史（高血壓、痛風、
     糖尿病、慢性腎臟病、高血脂，甚至任何自訂病史/過敏原）判定紅黃綠燈、個別菜色評估、
     肌少症熱量/蛋白質提醒與親切口語餐前叮嚀。
   - 預設採用高速 `gemini-3.5-flash-lite`（約 1 秒內回應），並具備多模型自動容錯備援。
2. 【臨床安全護欄 + 離線規則備案】：
   - 當組員 C 有提供具體數值（鈉、鉀、糖、熱量、蛋白質、普林）時，本機臨床規則會作為安全底線，
     確保急性紅燈絕不會被漏判或降級。
   - 若無網路、未設定 API Key 或手動關閉 AI 模式，自動無縫切換至本機多準則決策樹，確保系統 100% 穩定運作。
3. 【高齡聽力補償語音合成 (Edge-TTS)】：
   - 採用台灣繁體親切音色，內建 0.85x 慢速（rate="-15%"）、低頻溫暖人聲微調（pitch="-4Hz"）
     與清晰音量增益（volume="+10%"），若系統安裝 ffmpeg 亦可選擇開啟 500Hz~1500Hz 中低頻 EQ 增益。
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from typing import Any, Literal, Optional

import edge_tts
from dotenv import load_dotenv
from pydantic import BaseModel, Field

# 載入與模組同目錄（或當前目錄）的 .env 檔案
_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_MODULE_DIR, ".env"))
load_dotenv()


# =============================================================================
# Gemini Structured Output JSON Schema（確保真實世界 API 回傳 100% 結構化）
# =============================================================================
class DishAssessment(BaseModel):
    name: str = Field(description="菜色名稱")
    level: Literal["red", "yellow", "green"] = Field(
        description="單道菜色燈號：red=急症禁忌避免食用，yellow=需控制份量或進食順序，green=安全健康推薦"
    )
    reason: str = Field(description="給長者或照護者看的簡明判斷理由（15~35字繁體中文）")


class MealEvaluationSchema(BaseModel):
    overall_level: Literal["red", "yellow", "green"] = Field(
        description="整份餐點總燈號：只要有任何急性禁忌或紅燈菜色就必須是 red"
    )
    estimated_calories: int = Field(
        description="整份餐點預估總熱量 (kcal)。若輸入已提供有效數值則沿用，否則依常見台灣份量合理估算"
    )
    estimated_sodium: int = Field(
        description="整份餐點預估總鈉含量 (mg)。若輸入已提供有效數值則沿用，否則依常見台灣份量合理估算"
    )
    dish_assessments: list[DishAssessment] = Field(
        description="針對每一道菜色的逐項紅黃綠燈評估"
    )
    alerts: list[str] = Field(
        description="🔴 紅燈急症禁忌清單（針對長者病史之高風險菜色與具體醫學風險；若無則空陣列）"
    )
    cautions: list[str] = Field(
        description="🟡 黃燈提醒清單（份量控制、進食順序、熱量/蛋白質不足或過高等；若無則空陣列）"
    )
    praises: list[str] = Field(
        description="🟢 綠燈正面鼓勵清單（健康菜色、均衡營養等優點；若無則空陣列）"
    )
    sarcopenia_note: str = Field(
        description="針對高齡肌少症預防之熱量與蛋白質簡短建議（一句話，約20~40字繁體中文）"
    )
    speech_text: str = Field(
        description="80~120字溫暖親切的台灣口語餐前叮嚀，適合直接以語音朗讀給長輩聽，不可含任何 Markdown 符號或項目符號"
    )


class DietaryAdvisor:
    """
    長者個人化飲食建議推論引擎（Gemini 即時結構化判斷 + 本機臨床安全護欄 + Edge-TTS 聽力補償語音）
    """

    # 單餐醫學參考門檻（本機臨床安全護欄使用）
    SODIUM_LIMIT_NORMAL = 800          # 一般長者單餐鈉建議上限 (mg)
    SODIUM_LIMIT_HYPERTENSION = 600    # 高血壓 / 腎臟病單餐鈉警戒線 (mg)
    POTASSIUM_LIMIT_CKD = 800          # 慢性腎臟病單餐鉀警戒線 (mg)
    SUGAR_LIMIT_DIABETES = 25          # 糖尿病單餐精緻糖警戒線 (g)
    PROTEIN_MIN_SARCOPENIA = 15        # 一般高齡預防肌少症單餐建議最低蛋白質 (g)
    CALORIE_MIN_SUGGESTED = 350        # 單餐建議最低熱量 (kcal，過低易肌少症)
    CALORIE_MAX_SUGGESTED = 800        # 單餐建議最高熱量 (kcal)

    # Gemini 模型優先順序（兼顧 1 秒級即時性與備援穩定性）
    DEFAULT_MODELS = [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.8-flash",
    ]

    STATUS_MAP = {
        "red": ("🔴 紅燈（請注意急性禁忌）", "#E53E3E"),
        "yellow": ("🟡 黃燈（可食用，請控制份量）", "#DD6B20"),
        "green": ("🟢 綠燈（均衡健康，請安心享用）", "#38A169"),
    }

    def __init__(
        self,
        api_key: Optional[str] = None,
        use_ai: bool = True,
        voice: str = "zh-TW-HsiaoYuNeural",
        speech_rate: str = "-5%",
        speech_pitch: str = "+0Hz",
        speech_volume: str = "+0%",
        model_candidates: Optional[list[str]] = None,
    ):
        """
        初始化推論引擎

        :param api_key: Google Gemini API Key（未提供且 use_ai=True 時，會自動讀取環境變數 GEMINI_API_KEY）
        :param use_ai: 是否啟用 Gemini API 即時判斷（False 時強制走本機離線規則庫，不會呼叫網路）
        :param voice: Edge-TTS 音色，預設 'zh-TW-HsiaoYuNeural'（微軟台灣柔和女聲曉雨）
        :param speech_rate: 語速調整，預設 '-5%'（自然從容且不拖拍；亦可調為 '-15%' 0.85x）
        :param speech_pitch: 音高微調，預設 '+0Hz'（維持原聲最自然）
        :param speech_volume: 音量微調，預設 '+0%'（維持原聲不破音）
        :param model_candidates: 自訂 Gemini 模型備援順序
        """
        self.use_ai = use_ai
        self.api_key = (api_key if api_key is not None else os.getenv("GEMINI_API_KEY")) if use_ai else None
        self.voice = voice
        self.speech_rate = speech_rate
        self.speech_pitch = speech_pitch
        self.speech_volume = speech_volume
        self.model_candidates = model_candidates or list(self.DEFAULT_MODELS)

        self.genai_client = None
        if self.use_ai and self.api_key:
            try:
                from google import genai
                self.genai_client = genai.Client(api_key=self.api_key)
            except Exception as e:
                print(f"[警告] 初始化 Gemini Client 失敗，將切換至本機規則模式: {e}")

    # =========================================================================
    # 輸入正規化（兼容組員 B/C 各種格式與真實世界純文字菜名）
    # =========================================================================
    @staticmethod
    def _normalize_dishes(raw_dishes: Any) -> list[dict]:
        normalized = []
        if not raw_dishes:
            return normalized
        for item in raw_dishes:
            if isinstance(item, str):
                name = item.strip()
                if name:
                    normalized.append({"name": name})
            elif isinstance(item, dict):
                name = str(item.get("name", "")).strip()
                if name:
                    dish = dict(item)
                    dish["name"] = name
                    if "attributes" in dish and isinstance(dish["attributes"], str):
                        dish["attributes"] = [a.strip() for a in dish["attributes"].split(",") if a.strip()]
                    normalized.append(dish)
        return normalized

    @staticmethod
    def _normalize_conditions(raw_conditions: Any) -> list[str]:
        if not raw_conditions:
            return []
        if isinstance(raw_conditions, str):
            raw_conditions = [c.strip() for c in raw_conditions.replace("、", ",").split(",")]
        seen = []
        for c in raw_conditions:
            c_str = str(c).strip()
            if c_str and c_str not in seen:
                seen.append(c_str)
        return seen

    @staticmethod
    def _has_condition(conditions: list[str], keywords: tuple[str, ...]) -> bool:
        return any(any(kw in cond for kw in keywords) for cond in conditions)

    @staticmethod
    def _to_number(val: Any) -> Optional[float]:
        if val is None or val == "":
            return None
        try:
            num = float(val)
            return num if num >= 0 else None
        except (TypeError, ValueError):
            return None

    # =========================================================================
    # 主入口：評估餐點（即時 AI 結構化判斷 + 本機臨床安全護欄）
    # =========================================================================
    def evaluate_meal(self, elderly_profile: dict, meal_data: dict) -> dict:
        """
        執行個人化餐點風險評估與語音講稿生成。

        :param elderly_profile:
            {
                "name": "王阿公",
                "conditions": ["高血壓", "痛風", ...],  # 支援任意慢性病/過敏原
                "notes": "可選，如：牙口不好、醫師交代限鉀"
            }
        :param meal_data:
            {
                "dishes": ["海鮮鍋燒意麵", "鹹蛋苦瓜"]  # 或組員 B/C 提供的詳細 dict 清單
                "total_calories": 720,     # 選填；未填時由 Gemini 即時估算
                "total_sodium": 1250,      # 選填
                "total_potassium": 650,    # 選填（慢性腎臟病關鍵）
                "total_sugar": 12,         # 選填（糖尿病關鍵）
                "total_protein": 28,       # 選填（肌少症/腎病關鍵）
            }
        :return: 標準化結果 dict（含 overall_status, status_color, dish_assessments, alerts, cautions, praises, sarcopenia_note, speech_text, engine_used 等）
        """
        name = str(elderly_profile.get("name") or "長輩").strip()
        conditions = self._normalize_conditions(elderly_profile.get("conditions", []))
        profile_notes = str(elderly_profile.get("notes") or "").strip()

        dishes = self._normalize_dishes(meal_data.get("dishes", []))
        if not dishes:
            return {
                "overall_level": "yellow",
                "overall_status": "🟡 黃燈（尚未偵測到菜色）",
                "status_color": "#DD6B20",
                "total_calories": 0,
                "total_sodium": 0,
                "total_potassium": None,
                "total_sugar": None,
                "total_protein": None,
                "is_nutrition_estimated": False,
                "dish_assessments": [],
                "alerts": [],
                "cautions": ["尚未輸入或辨識到任何菜色，請重新拍照或輸入菜名。"],
                "praises": [],
                "sarcopenia_note": "請記得按時進食並攝取足夠蛋白質喔！",
                "speech_text": f"{name}您好，畫面中目前還沒有看到菜色喔，請再幫我拍一張清楚的餐盤照片吧！",
                "engine_used": "輸入檢查 (No Dishes Provided)",
            }

        total_calories = self._to_number(meal_data.get("total_calories"))
        total_sodium = self._to_number(meal_data.get("total_sodium"))
        total_potassium = self._to_number(meal_data.get("total_potassium"))
        total_sugar = self._to_number(meal_data.get("total_sugar"))
        total_protein = self._to_number(meal_data.get("total_protein"))

        # 若未提供總鈉量但各道菜有單獨提供 sodium，自動加總
        if total_sodium is None:
            dish_sodiums = [self._to_number(d.get("sodium")) for d in dishes]
            valid_sodiums = [s for s in dish_sodiums if s is not None]
            if valid_sodiums:
                total_sodium = sum(valid_sodiums)

        # ---------------------------------------------------------------------
        # 軌道一：優先使用 Gemini API 進行靈活即時食物風險判斷
        # ---------------------------------------------------------------------
        ai_result: Optional[MealEvaluationSchema] = None
        used_model: Optional[str] = None
        ai_error: Optional[str] = None

        if self.use_ai and self.genai_client:
            try:
                ai_result, used_model = self._evaluate_with_gemini(
                    name=name,
                    conditions=conditions,
                    profile_notes=profile_notes,
                    dishes=dishes,
                    total_calories=total_calories,
                    total_sodium=total_sodium,
                    total_potassium=total_potassium,
                    total_sugar=total_sugar,
                    total_protein=total_protein,
                )
            except Exception as e:
                ai_error = str(e)
                print(f"[提示] Gemini 即時推論失敗，自動切換至本機規則備案: {e}")

        if ai_result is not None:
            is_estimated = (total_calories is None) or (total_sodium is None)
            final_calories = int(round(total_calories)) if total_calories is not None else ai_result.estimated_calories
            final_sodium = int(round(total_sodium)) if total_sodium is not None else ai_result.estimated_sodium

            alerts = [a.strip() for a in ai_result.alerts if a.strip()]
            cautions = [c.strip() for c in ai_result.cautions if c.strip()]
            praises = [p.strip() for p in ai_result.praises if p.strip()]
            dish_assessments = [d.model_dump() for d in ai_result.dish_assessments]
            sarcopenia_note = ai_result.sarcopenia_note.strip()
            speech_text = self._clean_speech_text(ai_result.speech_text)

            # 軌道二：套用本機硬性臨床安全護欄（防止任何明確數值超標被漏判）
            guard_alerts, guard_cautions = self._apply_clinical_guardrails(
                conditions=conditions,
                dishes=dishes,
                total_calories=total_calories,
                total_sodium=total_sodium,
                total_potassium=total_potassium,
                total_sugar=total_sugar,
                total_protein=total_protein,
                existing_alerts=alerts,
                existing_cautions=cautions,
            )
            alerts.extend(guard_alerts)
            cautions.extend(guard_cautions)

            # 嚴格決定最終燈號（安全優先：有紅燈必為紅燈）
            level = ai_result.overall_level
            if alerts or any(d["level"] == "red" for d in dish_assessments):
                level = "red"
            elif level == "green" and (cautions or any(d["level"] == "yellow" for d in dish_assessments)):
                level = "yellow"

            overall_status, status_color = self.STATUS_MAP[level]
            return {
                "overall_level": level,
                "overall_status": overall_status,
                "status_color": status_color,
                "total_calories": final_calories,
                "total_sodium": final_sodium,
                "total_potassium": int(round(total_potassium)) if total_potassium is not None else None,
                "total_sugar": round(total_sugar, 1) if total_sugar is not None else None,
                "total_protein": round(total_protein, 1) if total_protein is not None else None,
                "is_nutrition_estimated": is_estimated,
                "dish_assessments": dish_assessments,
                "alerts": alerts,
                "cautions": cautions,
                "praises": praises,
                "sarcopenia_note": sarcopenia_note,
                "speech_text": speech_text,
                "engine_used": f"Gemini 即時推論 ({used_model}) + 臨床安全護欄",
            }

        # ---------------------------------------------------------------------
        # 離線備案：本機規則引擎（無網路 / 關閉 AI / API 失敗時 100% 可運作）
        # ---------------------------------------------------------------------
        return self._evaluate_local_fallback(
            name=name,
            conditions=conditions,
            dishes=dishes,
            total_calories=total_calories,
            total_sodium=total_sodium,
            total_potassium=total_potassium,
            total_sugar=total_sugar,
            total_protein=total_protein,
            fallback_reason=ai_error,
        )

    # =========================================================================
    # Gemini API 即時結構化營養醫學推論
    # =========================================================================
    def _evaluate_with_gemini(
        self,
        name: str,
        conditions: list[str],
        profile_notes: str,
        dishes: list[dict],
        total_calories: Optional[float],
        total_sodium: Optional[float],
        total_potassium: Optional[float],
        total_sugar: Optional[float],
        total_protein: Optional[float],
    ) -> tuple[MealEvaluationSchema, str]:
        from google.genai import types

        cond_str = "、".join(conditions) if conditions else "無特定慢性病（一般高齡保健與防肌少症）"
        nutrition_lines = []
        if total_calories is not None:
            nutrition_lines.append(f"- 已知總熱量：{int(round(total_calories))} kcal")
        else:
            nutrition_lines.append("- 總熱量：未提供，請依台灣常見份量合理估算")
        if total_sodium is not None:
            nutrition_lines.append(f"- 已知總鈉含量：{int(round(total_sodium))} mg")
        else:
            nutrition_lines.append("- 總鈉含量：未提供，請依台灣常見烹調方式合理估算")
        if total_potassium is not None:
            nutrition_lines.append(f"- 已知總鉀含量：{int(round(total_potassium))} mg")
        if total_sugar is not None:
            nutrition_lines.append(f"- 已知精緻糖量：{total_sugar} g")
        if total_protein is not None:
            nutrition_lines.append(f"- 已知蛋白質：{total_protein} g")

        dishes_json = json.dumps(dishes, ensure_ascii=False)

        prompt = f"""你是台灣資深臨床營養師與高齡照護專家，正在為「食在安心 CarePlate」智慧飲食守護系統即時評估長輩即將享用的餐點。
請根據真實台灣飲食與醫學營養知識，**靈活且準確地判斷每一道菜**（不可只依賴標籤，必須根據菜色真實食材、湯汁、調味、烹調法與**實際份量**判斷風險）。

【長者資料】
- 稱呼：{name}
- 病史/特殊狀況：{cond_str}
- 其他備註：{profile_notes or "無"}

【本餐菜色與份量資料（可能來自影像辨識或手動輸入）】
{dishes_json}

【營養數據】
{chr(10).join(nutrition_lines)}

【份量與臨床判斷準則】
0. ⚖️ **份量加權原則（極重要）**：
   - 若菜色有標註份量（如 `portion`、`grams` 或菜名中含「半碗、兩大碗、一口、3塊、150g」），**務必依實際份量按比例估算熱量與鈉含量，並動態調整紅黃綠燈等級**（例如：滷肉飯半碗可能為黃燈，兩大碗則是高熱量高鈉紅/重度黃燈；但像腎臟病喝楊桃汁或過敏原，即使只有一口仍為紅燈）。
   - 若未標註份量，請以台灣長輩一般單人份量（約 1 碗 / 1 小盤）合理估算。
1. 🔴 紅燈 (alerts / level="red") —— 急性健康禁忌，必須明確勸阻不吃或淺嚐即止：
   - 痛風：高普林食物（久燉肉湯/火鍋湯底/濃雞湯/動物內臟/帶殼海鮮/小魚乾/發芽豆類/啤酒等）。
   - 高血壓：高鈉食物（單餐鈉 > 600mg、醃漬物如醬瓜/豆腐乳/鹹蛋/臘肉/滷汁/泡麵/重鹹湯頭等）。
   - 慢性腎臟病：高鉀食材與濃縮湯汁（濃肉湯/菜湯/生菜蔬果汁/香蕉/奇異果/火龍果/楊桃絕對禁止/高磷加工品/重鹹醬料等）。
   - 過敏原或特殊禁忌：只要與長者備註或病史衝突即列紅燈。
2. 🟡 黃燈 (cautions / level="yellow") —— 可食用但需控制份量、去皮去汁或調整進食順序：
   - 糖尿病：高 GI 精緻澱粉（白粥/滷肉飯/白吐司/麵線/勾芡羹湯）或含糖飲料甜點 → 提醒「先吃青菜與蛋白質，澱粉吃半碗」。
   - 高血脂：油炸物、肥肉、五花肉、奶油甜點、內臟 → 提醒去皮減油。
   - 肌少症預防：若整餐熱量低於 350 大卡或缺乏優質蛋白質，必須提醒長輩吃太少容易肌少症無力，建議補充豆魚蛋肉或牛奶（但若合併慢性腎臟病則需提醒適量優質蛋白、不可過量）。
   - 若單餐熱量超過 800 大卡，提醒份量稍多可分餐或減少飯量。
3. 🟢 綠燈 (praises / level="green") —— 正面肯定安全健康菜色（深綠蔬菜、清蒸魚/豆腐/雞胸等原型食物、適中熱量），提升長輩成就感。
4. 【語音朗讀稿 speech_text 嚴格規則 —— 要像真的台灣家人坐在餐桌旁隨口叮嚀，絕對禁止 AI 客服腔與衛教官腔！】：
   - **絕對禁止出現這些假假的客服／教科書字眼與 TTS 破音語助詞**：「囉」「嚕」「呦」「耶」「呀」「您好呀」「平安呀」「把關」「值得稱讚」「安心享用」「胃口大開」「身體健康」「用餐愉快」「纖維質」「膳食纖維」「營養均衡」「精緻澱粉」「普林」「高鈉」「血糖飆升」「營養師建議」「對身體造成負擔」。特別注意：**絕對不可出現「囉」這個字**（請一律改用「了」）。
   - **改用台灣人平常在家講的大白話**：
     * 把「普林高容易痛風」改成「湯太濃了，喝了怕你腳會痛」。
     * 把「鈉含量過高影響血壓」改成「這個有點太鹹，吃了血壓容易衝上去」。
     * 把「高GI影響血糖」改成「飯吃太多血糖容易高，先吃半碗就好」。
     * 把「高纖蔬菜值得稱讚」改成「這盤青菜很清爽，可以先多夾一點」。
   - **針對語音合成 (TTS) 的自然斷句技巧**：
     * 每一小句控制在 **5～12 個字**，多用「，」和「。」讓聲音自然停頓換氣。
     * **全文最多只能用 0～1 個驚嘆號「！」**（太多驚嘆號會讓語音引擎講話像假掰的廣播主持人），盡量用句號「。」收尾，語氣才會平實溫暖。
     * 總字數精簡在 **55～85 字**（短而精準，像家人真的會說的話）。
     * **禁止**任何 Markdown 符號、括號、數字清單或表情符號。
   - **正確語氣範例（請模仿這種自然真實感，不要照抄菜名）**：
     * 紅燈範例：「{name}，要吃飯了。今天這盤高麗菜很清淡，可以先多夾一點。不過那碗雞湯太濃又太鹹了，喝了怕你腳會痛、血壓也會上去，今天先不要喝好不好。滷肉飯吃半碗就好，你慢慢吃喔。」
     * 綠燈範例：「{name}，今天這餐看起來很不錯。蒸魚跟青菜都很清淡，飯的份量也剛剛好，全部都可以放心吃。趁熱慢慢吃喔。」
"""

        last_err = None
        for model_name in self.model_candidates:
            try:
                response = self.genai_client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.2,
                        response_mime_type="application/json",
                        response_schema=MealEvaluationSchema,
                    ),
                )
                if response and response.text:
                    parsed = MealEvaluationSchema.model_validate_json(response.text)
                    return parsed, model_name
            except Exception as e:
                last_err = e
                continue

        raise RuntimeError(f"所有候選 Gemini 模型皆無法完成推論: {last_err}")

    # =========================================================================
    # 本機臨床安全護欄（確保明確的數值紅線 100% 被守住）
    # =========================================================================
    def _apply_clinical_guardrails(
        self,
        conditions: list[str],
        dishes: list[dict],
        total_calories: Optional[float],
        total_sodium: Optional[float],
        total_potassium: Optional[float],
        total_sugar: Optional[float],
        total_protein: Optional[float],
        existing_alerts: list[str],
        existing_cautions: list[str],
    ) -> tuple[list[str], list[str]]:
        extra_alerts: list[str] = []
        extra_cautions: list[str] = []
        alerts_blob = " ".join(existing_alerts)
        cautions_blob = " ".join(existing_cautions)

        has_htn = self._has_condition(conditions, ("高血壓", "血壓"))
        has_ckd = self._has_condition(conditions, ("腎臟", "腎病", "洗腎"))
        has_gout = self._has_condition(conditions, ("痛風", "高尿酸", "尿酸"))
        has_dm = self._has_condition(conditions, ("糖尿", "高血糖", "血糖"))

        # 1. 高血壓/腎臟病 + 明確總鈉超標
        if (has_htn or has_ckd) and total_sodium is not None and total_sodium > self.SODIUM_LIMIT_HYPERTENSION:
            if "鈉" not in alerts_blob and "鹹" not in alerts_blob:
                extra_alerts.append(
                    f"【安全護欄】本餐鈉含量達 {int(round(total_sodium))} 毫克，超過單餐 {self.SODIUM_LIMIT_HYPERTENSION} 毫克安全上限，請減少沾醬與湯汁。"
                )

        # 2. 慢性腎臟病 + 明確總鉀超標
        if has_ckd and total_potassium is not None and total_potassium > self.POTASSIUM_LIMIT_CKD:
            if "鉀" not in alerts_blob:
                extra_alerts.append(
                    f"【安全護欄】本餐鉀含量達 {int(round(total_potassium))} 毫克，慢性腎臟病長者需嚴防高血鉀風險，請勿飲用菜湯與濃縮湯汁。"
                )

        # 3. 痛風 + 菜色明確標記高普林
        if has_gout:
            for d in dishes:
                if d.get("purine") == "高" or "高普林" in d.get("attributes", []):
                    if d["name"] not in alerts_blob and "普林" not in alerts_blob:
                        extra_alerts.append(
                            f"【安全護欄】【{d['name']}】屬於高普林餐點，痛風長者建議避免食用以免急性發作。"
                        )

        # 4. 糖尿病 + 明確高糖
        if has_dm and total_sugar is not None and total_sugar > self.SUGAR_LIMIT_DIABETES:
            if "糖" not in alerts_blob and "糖" not in cautions_blob:
                extra_cautions.append(
                    f"【安全護欄】本餐含糖量達 {total_sugar} 克，糖尿病長者建議減量食用並先吃蔬菜穩定血糖。"
                )

        # 5. 肌少症防線：熱量或蛋白質明確過低（排除腎病限蛋白）
        if total_calories is not None and 0 < total_calories < self.CALORIE_MIN_SUGGESTED:
            if "肌少" not in cautions_blob and "熱量" not in cautions_blob:
                extra_cautions.append(
                    f"【安全護欄】本餐總熱量僅約 {int(round(total_calories))} 大卡偏低，長期吃太少易引發肌少症，餐間記得補充點心。"
                )
        if not has_ckd and total_protein is not None and total_protein < self.PROTEIN_MIN_SARCOPENIA:
            if "蛋白" not in cautions_blob and "肌少" not in cautions_blob:
                extra_cautions.append(
                    f"【安全護欄】本餐蛋白質僅約 {total_protein} 克偏少，建議多搭配豆腐、蛋或清蒸魚預防肌少症。"
                )

        return extra_alerts, extra_cautions

    # =========================================================================
    # 本機離線規則引擎（無 API / 離線時 100% 可運作的備援方案）
    # =========================================================================
    def _evaluate_local_fallback(
        self,
        name: str,
        conditions: list[str],
        dishes: list[dict],
        total_calories: Optional[float],
        total_sodium: Optional[float],
        total_potassium: Optional[float],
        total_sugar: Optional[float],
        total_protein: Optional[float],
        fallback_reason: Optional[str] = None,
    ) -> dict:
        has_htn = self._has_condition(conditions, ("高血壓", "血壓"))
        has_ckd = self._has_condition(conditions, ("腎臟", "腎病", "洗腎"))
        has_gout = self._has_condition(conditions, ("痛風", "高尿酸", "尿酸"))
        has_dm = self._has_condition(conditions, ("糖尿", "高血糖", "血糖"))
        has_hl = self._has_condition(conditions, ("高血脂", "血脂", "膽固醇"))

        alerts: list[str] = []
        cautions: list[str] = []
        praises: list[str] = []
        dish_assessments: list[dict] = []

        # 擴充常見台灣飲食關鍵字（離線保底）
        high_purine_kw = ("肉湯", "雞湯", "排骨湯", "火鍋", "內臟", "豬肝", "大腸", "海鮮", "蝦", "蟹", "蛤蜊", "牡蠣", "蚵", "吻仔魚", "小魚乾")
        high_sodium_kw = ("醬瓜", "豆腐乳", "鹹蛋", "鹹鴨蛋", "臘肉", "香腸", "培根", "泡麵", "滷", "鹹菜", "酸菜", "筍乾", "麻辣", "肉鬆", "醃")
        high_potassium_kw = ("濃湯", "肉湯", "菜湯", "楊桃", "香蕉", "奇異果", "火龍果", "精力湯", "蔬果汁", "地瓜葉", "菠菜")
        high_gi_sugar_kw = ("珍奶", "奶茶", "冬瓜茶", "甜湯", "蛋糕", "麵包", "吐司", "白粥", "稀飯", "滷肉飯", "羹", "糖醋", "含糖")
        high_fat_kw = ("炸", "鹹酥雞", "排骨", "控肉", "爌肉", "豬腳", "三層肉", "五花肉", "肥肉", "臭豆腐")
        healthy_kw = ("清蒸", "燙", "水煮", "清炒", "青菜", "高麗菜", "花椰菜", "地瓜葉", "菠菜", "空心菜", "鱸魚", "鯛魚", "豆腐", "糙米", "五穀")

        for d in dishes:
            d_name = d["name"]
            attrs = d.get("attributes", [])
            purine = d.get("purine", "")
            d_sodium = self._to_number(d.get("sodium")) or 0
            d_level = "green"
            reasons: list[str] = []

            if has_gout and (purine == "高" or "高普林" in attrs or any(k in d_name for k in high_purine_kw)):
                d_level = "red"
                msg = f"【{d_name}】普林含量較高，容易誘發急性痛風關節炎，建議避免食用或喝湯。"
                alerts.append(msg)
                reasons.append("痛風高普林風險")

            if has_ckd and ("高鉀" in attrs or "高鈉" in attrs or any(k in d_name for k in high_potassium_kw)):
                d_level = "red"
                msg = f"【{d_name}】可能含高鉀或濃縮湯汁，對慢性腎臟病負擔較大，請避免飲用或食用。"
                alerts.append(msg)
                reasons.append("腎臟病高鉀/濃湯禁忌")

            if has_htn and (d_sodium > 300 or "醃漬物" in attrs or "高鈉" in attrs or any(k in d_name for k in high_sodium_kw)):
                d_level = "red"
                msg = f"【{d_name}】屬於較高鈉菜色，高血壓長者建議淺嚐即可、勿淋醬汁或喝湯。"
                alerts.append(msg)
                reasons.append("高血壓高鈉風險")

            if has_dm and ("高GI" in attrs or "含糖" in attrs or any(k in d_name for k in high_gi_sugar_kw)):
                if d_level != "red":
                    d_level = "yellow"
                msg = f"【{d_name}】容易讓血糖上升較快，建議先吃青菜再吃，並控制份量。"
                cautions.append(msg)
                reasons.append("糖尿病控糖提醒")

            if has_hl and ("油炸" in attrs or "高脂" in attrs or any(k in d_name for k in high_fat_kw)):
                if d_level != "red":
                    d_level = "yellow"
                msg = f"【{d_name}】油脂較高，高血脂長者建議去皮去油、減少份量。"
                cautions.append(msg)
                reasons.append("高血脂控油提醒")

            if d_level == "green":
                if "高纖" in attrs or "深綠蔬菜" in attrs or "優質蛋白" in attrs or any(k in d_name for k in healthy_kw):
                    praises.append(f"【{d_name}】清爽少負擔，是很好的健康菜色，可以安心享用！")
                    reasons.append("清爽原型健康食材")
                else:
                    reasons.append("目前未檢出明顯急性禁忌，適量均衡享用")

            dish_assessments.append({
                "name": d_name,
                "level": d_level,
                "reason": "；".join(reasons),
            })

        # 整餐數值檢驗
        if (has_htn or has_ckd) and total_sodium is not None and total_sodium > self.SODIUM_LIMIT_HYPERTENSION:
            alerts.append(f"本餐總鈉量約 {int(round(total_sodium))} 毫克，超過單餐 {self.SODIUM_LIMIT_HYPERTENSION} 毫克上限，容易造成血壓升高。")

        if has_ckd and total_potassium is not None and total_potassium > self.POTASSIUM_LIMIT_CKD:
            alerts.append(f"本餐總鉀量約 {int(round(total_potassium))} 毫克偏高，慢性腎臟病長者需特別留意。")

        if has_dm and total_sugar is not None and total_sugar > self.SUGAR_LIMIT_DIABETES:
            cautions.append(f"本餐精緻糖量約 {total_sugar} 克偏高，請減量食用含糖飲品或甜點。")

        sarcopenia_note = "請維持均衡熱量與優質蛋白質攝取，才能維持肌力、預防肌少症喔！"
        if total_calories is not None and total_calories > 0:
            if total_calories < self.CALORIE_MIN_SUGGESTED:
                cautions.append(f"本餐總熱量偏低（僅約 {int(round(total_calories))} 大卡），長期吃太少容易引發肌少症，下午記得補充點心喔！")
                sarcopenia_note = f"本餐熱量僅約 {int(round(total_calories))} 大卡偏低，建議補充豆漿、牛奶或蒸蛋預防肌少症。"
            elif total_calories > self.CALORIE_MAX_SUGGESTED:
                cautions.append(f"本餐總熱量偏高（約 {int(round(total_calories))} 大卡），主食米飯或油脂類可以少吃兩口。")
            else:
                praises.append(f"本餐總熱量適中（約 {int(round(total_calories))} 大卡），能提供足夠體力又不造成負擔！")

        if not has_ckd and total_protein is not None and total_protein < self.PROTEIN_MIN_SARCOPENIA:
            cautions.append(f"本餐蛋白質約 {total_protein} 克偏少，建議增加清蒸魚、豆腐或雞蛋以維持肌力。")
            sarcopenia_note = f"本餐蛋白質約 {total_protein} 克略少，建議多搭配豆魚蛋肉類預防肌少症。"

        if alerts:
            level = "red"
        elif cautions:
            level = "yellow"
        else:
            level = "green"

        overall_status, status_color = self.STATUS_MAP[level]

        # 組合自然台灣家常口語朗讀文字
        speech_parts = [f"{name}，要吃飯了。"]
        if praises:
            speech_parts.append(praises[0].replace("！", "。"))
        if alerts:
            speech_parts.append("不過要提醒你一下，" + alerts[0].replace("！", "。"))
        elif cautions:
            speech_parts.append("小小提醒一下，" + cautions[0].replace("！", "。"))
        speech_parts.append("你趁熱慢慢吃喔。")
        speech_text = self._clean_speech_text("".join(speech_parts))

        engine_label = "本機規則引擎 (Local Offline Rule Engine)"
        if fallback_reason:
            engine_label = "本機規則備案 (AI 暫時不可用，已自動降級)"

        return {
            "overall_level": level,
            "overall_status": overall_status,
            "status_color": status_color,
            "total_calories": int(round(total_calories)) if total_calories is not None else 0,
            "total_sodium": int(round(total_sodium)) if total_sodium is not None else 0,
            "total_potassium": int(round(total_potassium)) if total_potassium is not None else None,
            "total_sugar": round(total_sugar, 1) if total_sugar is not None else None,
            "total_protein": round(total_protein, 1) if total_protein is not None else None,
            "is_nutrition_estimated": False,
            "dish_assessments": dish_assessments,
            "alerts": alerts,
            "cautions": cautions,
            "praises": praises,
            "sarcopenia_note": sarcopenia_note,
            "speech_text": speech_text,
            "engine_used": engine_label,
        }

    @staticmethod
    def _clean_speech_text(text: str) -> str:
        cleaned = text.strip()
        for ch in ("*", "#", "`", "【", "】", "🔴", "🟡", "🟢", "📢"):
            cleaned = cleaned.replace(ch, "")
        # 強制過濾 Edge-TTS 容易念成多音節或顯得假掰的語助詞
        tts_replacements = {
            "囉": "了",
            "嚕": "了",
            "呦": "喔",
            "耶": "",
        }
        for bad, good in tts_replacements.items():
            cleaned = cleaned.replace(bad, good)
        return " ".join(cleaned.split())

    # =========================================================================
    # 高齡聽力補償語音合成 (Edge-TTS + 選用 ffmpeg 500Hz~1500Hz EQ 增益)
    # =========================================================================
    async def generate_voice_async(
        self,
        text: str,
        output_path: str,
        enable_eq: bool = True,
    ) -> str:
        """
        異步產生高齡聽力補償語音檔（.mp3）
        - 語速慢速調校（預設 0.85x / -15%）
        - 溫暖中低頻音高微調（預設 -4Hz）與清晰音量（+10%）
        - 若系統安裝 ffmpeg 且 enable_eq=True，自動疊加 500Hz~1500Hz 中低頻 EQ 增益
        """
        abs_output = os.path.abspath(output_path)
        os.makedirs(os.path.dirname(abs_output), exist_ok=True)

        clean_text = self._clean_speech_text(text)
        communicate = edge_tts.Communicate(
            clean_text,
            self.voice,
            rate=self.speech_rate,
            pitch=self.speech_pitch,
            volume=self.speech_volume,
        )
        await communicate.save(abs_output)

        if enable_eq and shutil.which("ffmpeg"):
            self._apply_elderly_eq_ffmpeg(abs_output)

        return abs_output

    @staticmethod
    def _apply_elderly_eq_ffmpeg(mp3_path: str) -> None:
        """若部署環境具備 ffmpeg，針對 500Hz~1500Hz 中低頻人聲頻段進行 +4dB 增益。"""
        tmp_path = mp3_path + ".eq.mp3"
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", mp3_path,
                    "-af", "equalizer=f=1000:t=h:w=1000:g=4",
                    tmp_path,
                ],
                check=True,
                timeout=15,
            )
            os.replace(tmp_path, mp3_path)
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def generate_voice(
        self,
        text: str,
        output_path: str = "advice.mp3",
        enable_eq: bool = True,
    ) -> str:
        """
        同步包裝函式（支援一般腳本與 Streamlit 等已有 event loop 的環境）
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(
                    asyncio.run,
                    self.generate_voice_async(text, output_path, enable_eq=enable_eq),
                ).result()
        return asyncio.run(self.generate_voice_async(text, output_path, enable_eq=enable_eq))
