"""
CarePlate (食在安心) - 組員 D 專屬互動測試平台
檔案：demo_app.py
啟動指令：python -m streamlit run demo_app.py --server.port 8502 --browser.gatherUsageStats false

功能：
1. 長者個人病史自訂（高血壓、痛風、糖尿病、慢性腎臟病、高血脂 + 任意自訂病史/過敏原）
2. 支援「菜色 ＋ 份量」自由編輯表格（模擬組員 B 影像辨識輸出，並依份量即時加減風險與熱量）
3. 支援組員 C 完整營養數值輸入，或由 Gemini API 依菜色與份量即時估算
4. 自然人聲語音調校：消除變聲器失真（原音 0Hz）、提供 6 種神經元音色與側邊欄 1 秒試聽功能
5. 即時切換 Gemini AI 推論 vs. 本機離線規則備案，並於網頁直接試聽與下載 .mp3 語音檔
"""

import os
import re
import time
import streamlit as st
from dietary_advisor import DietaryAdvisor

st.set_page_config(
    page_title="CarePlate - 組員 D 飲食建議與語音測試台",
    page_icon="🍲",
    layout="wide",
)

st.markdown(
    """
    <style>
        .big-status { font-size: 28px !important; font-weight: 800; }
        .dish-card {
            padding: 12px 16px;
            border-radius: 10px;
            margin-bottom: 8px;
            border-left: 6px solid;
            background-color: rgba(128, 128, 128, 0.08);
        }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🍲 CarePlate（食在安心）— 組員 D 飲食建議與自然語音調校台")
st.caption("支援真實世界任意「菜色＋份量」即時 API 判斷、長者慢性病紅黃綠燈、肌少症防線與高齡友善自然語音朗讀。")

# -----------------------------------------------------------------------------
# 預設情境資料（含份量資訊，模擬組員 B 影像辨識輸出）
# -----------------------------------------------------------------------------
PRESETS = {
    "A": {
        "dishes_rows": [
            {"菜色名稱": "滷肉飯", "份量": "1 碗"},
            {"菜色名稱": "老母雞燉筍乾肉湯", "份量": "1 大碗"},
            {"菜色名稱": "清炒高麗菜", "份量": "1 盤"},
        ],
        "use_custom_nutrition": True,
        "calories": 720,
        "sodium": 1250,
        "potassium": 520,
        "sugar": 8.0,
        "protein": 24.0,
    },
    "B": {
        "dishes_rows": [
            {"菜色名稱": "炸排骨便當", "份量": "1 份"},
            {"菜色名稱": "黑糖珍珠奶茶", "份量": "1 大杯（全糖）"},
            {"菜色名稱": "炒豆干", "份量": "半盤"},
        ],
        "use_custom_nutrition": True,
        "calories": 890,
        "sodium": 750,
        "potassium": 410,
        "sugar": 42.0,
        "protein": 26.0,
    },
    "C": {
        "dishes_rows": [
            {"菜色名稱": "清蒸鱸魚", "份量": "1 尾（半片）"},
            {"菜色名稱": "燙地瓜葉", "份量": "1 盤"},
            {"菜色名稱": "糙米飯", "份量": "半碗"},
            {"菜色名稱": "紫菜蛋花湯", "份量": "1 小碗"},
        ],
        "use_custom_nutrition": True,
        "calories": 520,
        "sodium": 420,
        "potassium": 480,
        "sugar": 3.0,
        "protein": 30.0,
    },
    "D": {
        "dishes_rows": [
            {"菜色名稱": "海鮮鍋燒意麵", "份量": "1 大碗"},
            {"菜色名稱": "鹹蛋苦瓜", "份量": "半盤"},
            {"菜色名稱": "香蕉牛奶", "份量": "1 杯（500ml）"},
        ],
        "use_custom_nutrition": False,
        "calories": 0,
        "sodium": 0,
        "potassium": 0,
        "sugar": 0.0,
        "protein": 0.0,
    },
}


def apply_preset(key: str) -> None:
    p = PRESETS[key]
    st.session_state["dishes_rows"] = [dict(r) for r in p["dishes_rows"]]
    st.session_state["table_version"] = st.session_state.get("table_version", 0) + 1
    st.session_state["use_custom_nutrition"] = p["use_custom_nutrition"]
    st.session_state["calories_input"] = p["calories"]
    st.session_state["sodium_input"] = p["sodium"]
    st.session_state["potassium_input"] = p["potassium"]
    st.session_state["sugar_input"] = p["sugar"]
    st.session_state["protein_input"] = p["protein"]


if "dishes_rows" not in st.session_state:
    apply_preset("A")

# -----------------------------------------------------------------------------
# 側邊欄：長者病史與自然語音調校
# -----------------------------------------------------------------------------
st.sidebar.header("👵 1. 長者個人病史設定")
elderly_name = st.sidebar.text_input("長輩姓名 / 稱呼", value="王阿公")

selected_conditions = st.sidebar.multiselect(
    "常見慢性病（可複選）",
    options=["高血壓", "痛風", "糖尿病", "慢性腎臟病", "高血脂"],
    default=["高血壓", "痛風"],
    help="引擎將結合這些慢性病進行即時禁忌把關。",
)

custom_condition_text = st.sidebar.text_input(
    "其他自訂病史或過敏原（選填）",
    value="",
    placeholder="例如：對蝦蟹過敏、吞嚥困難、胃食道逆流",
)

profile_notes = st.sidebar.text_input(
    "照護備註（選填）",
    value="",
    placeholder="例如：牙口不好、醫師交代每日限鈉",
)

st.sidebar.markdown("---")
st.sidebar.header("🔊 2. 自然語音與聽力補償調校")

VOICE_OPTIONS = [
    ("zh-TW-HsiaoYuNeural", "台灣柔和女聲（曉雨）- 較自然推薦"),
    ("zh-TW-YunJheNeural", "台灣溫厚男聲（雲哲）- 親切穩重"),
    ("zh-TW-HsiaoChenNeural", "台灣清晰女聲（曉臻）- 播報風格"),
    ("en-US-AvaMultilingualNeural", "新一代多語自然女聲（Ava v2）- 語氣最流暢"),
    ("zh-CN-XiaoxiaoNeural", "高擬真情感女聲（曉曉）- 擬真度高"),
    ("zh-CN-YunxiNeural", "溫暖自然男聲（雲希）- 柔和流暢"),
]

voice_choice = st.sidebar.selectbox(
    "朗讀音色選擇（建議多試聽比較）",
    options=VOICE_OPTIONS,
    format_func=lambda x: x[1],
)[0]

speech_speed = st.sidebar.slider(
    "語速調節（建議 0.95x~1.00x 最自然；0.85x 為慢速模式）",
    min_value=0.80,
    max_value=1.05,
    value=0.95,
    step=0.01,
    format="%.2fx",
    help="透過短句停頓放慢節奏，比硬拉低語速自然許多。",
)
rate_offset = int(round((speech_speed - 1.0) * 100))
rate_str = f"{rate_offset:+d}%"

pitch_hz = st.sidebar.slider(
    "音高微調（建議保持 0Hz 避免變聲器失真）",
    min_value=-6,
    max_value=4,
    value=0,
    step=1,
    format="%+dHz",
    help="保持 0Hz 最接近真人原聲；若非必要不建議調音高。",
)
pitch_str = f"{pitch_hz:+d}Hz"

# 側邊欄 1 秒快速試聽按鈕（免等 AI，馬上挑自己喜歡的聲音）
if st.sidebar.button("🎧 1 秒試聽目前音色", use_container_width=True):
    sample_line = f"{elderly_name}，要吃飯了。這盤青菜很清淡，可以先多夾一點。不過那碗湯有點太鹹了，今天先不要喝，你慢慢吃喔。"
    preview_advisor = DietaryAdvisor(
        use_ai=False,
        voice=voice_choice,
        speech_rate=rate_str,
        speech_pitch=pitch_str,
    )
    preview_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice_preview.mp3")
    preview_advisor.generate_voice(sample_line, preview_path)
    with open(preview_path, "rb") as f:
        st.sidebar.audio(f.read(), format="audio/mp3", autoplay=True)

st.sidebar.markdown("---")
use_gemini = st.sidebar.toggle(
    "啟用 Gemini API 即時靈活判斷",
    value=True,
    help="開啟：呼叫 Gemini 即時評估任何菜色與份量；關閉：純使用本機離線規則庫。",
)

# -----------------------------------------------------------------------------
# 主畫面：餐點與份量輸入（支援自由編輯表格 + 一鍵情境）
# -----------------------------------------------------------------------------
st.subheader("🍽️ 餐盤菜色與份量輸入（實際上線時由組員 B 影像辨識自動帶入）")

b1, b2, b3, b4 = st.columns(4)
if b1.button("🔴 情境 A：高鈉痛風便當", use_container_width=True):
    apply_preset("A")
    st.rerun()
if b2.button("🟡 情境 B：高糖高熱量炸物", use_container_width=True):
    apply_preset("B")
    st.rerun()
if b3.button("🟢 情境 C：均衡清蒸鱸魚餐", use_container_width=True):
    apply_preset("C")
    st.rerun()
if b4.button("⚡ 情境 D：純菜色＋份量即時 AI 判斷", use_container_width=True):
    apply_preset("D")
    st.rerun()

col_left, col_right = st.columns([1.3, 1])

with col_left:
    st.caption("👇 可直接點格子修改菜名與份量（例如改「半碗」vs「2 大碗」），或點表格最下方 `+` 新增任意真實菜色：")
    edited_rows = st.data_editor(
        st.session_state["dishes_rows"],
        key=f"dish_editor_{st.session_state.get('table_version', 0)}",
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "菜色名稱": st.column_config.TextColumn("菜色名稱", width="medium", required=True),
            "份量": st.column_config.TextColumn(
                "估計份量（組員 B 傳入）",
                width="small",
                default="1 份",
                help="例如：淺嚐幾口、半碗、1 碗、2 大碗、1 盤、約 150g",
            ),
        },
    )

with col_right:
    use_custom_nutrition = st.checkbox(
        "填入組員 C 提供的精確營養數值（不勾選則由 Gemini 依份量即時估算）",
        key="use_custom_nutrition",
    )
    if use_custom_nutrition:
        n1, n2 = st.columns(2)
        with n1:
            calories_input = st.number_input("總熱量 (kcal)", min_value=0, step=50, key="calories_input")
            potassium_input = st.number_input("總鉀含量 (mg)", min_value=0, step=50, key="potassium_input")
            protein_input = st.number_input("蛋白質 (g)", min_value=0.0, step=2.0, key="protein_input")
        with n2:
            sodium_input = st.number_input("總鈉含量 (mg)", min_value=0, step=50, key="sodium_input")
            sugar_input = st.number_input("精緻糖 (g)", min_value=0.0, step=2.0, key="sugar_input")
    else:
        st.info("💡 **純菜色＋份量即時模式**：Gemini API 會根據你在左邊填的「每道菜名稱＋實際份量」，動態估算總熱量、總鈉量與紅黃綠燈風險！")

st.markdown("---")

# -----------------------------------------------------------------------------
# 執行推論與語音合成
# -----------------------------------------------------------------------------
if st.button("🚀 執行即時紅黃綠燈判斷 ＋ 生成自然語音朗讀", type="primary", use_container_width=True):
    dish_list = []
    for row in edited_rows:
        d_name = str(row.get("菜色名稱") or "").strip()
        d_portion = str(row.get("份量") or "").strip()
        if d_name:
            entry = {"name": d_name}
            if d_portion:
                entry["portion"] = d_portion
            dish_list.append(entry)

    if not dish_list:
        st.warning("請至少輸入一道菜色名稱再開始分析喔！")
        st.stop()

    all_conditions = list(selected_conditions)
    if custom_condition_text.strip():
        extra = [c.strip() for c in re.split(r"[,，、;；]+", custom_condition_text) if c.strip()]
        all_conditions.extend(extra)

    meal_info: dict = {"dishes": dish_list}
    if use_custom_nutrition:
        meal_info["total_calories"] = calories_input
        meal_info["total_sodium"] = sodium_input
        if potassium_input > 0:
            meal_info["total_potassium"] = potassium_input
        if sugar_input > 0:
            meal_info["total_sugar"] = sugar_input
        if protein_input > 0:
            meal_info["total_protein"] = protein_input

    profile = {
        "name": elderly_name,
        "conditions": all_conditions,
        "notes": profile_notes,
    }

    with st.spinner("正在進行個人化營養醫學推論與語音合成..."):
        t0 = time.time()
        advisor = DietaryAdvisor(
            use_ai=use_gemini,
            voice=voice_choice,
            speech_rate=rate_str,
            speech_pitch=pitch_str,
        )
        result = advisor.evaluate_meal(profile, meal_info)
        eval_sec = time.time() - t0

        audio_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_play.mp3")
        t1 = time.time()
        advisor.generate_voice(result["speech_text"], audio_path)
        tts_sec = time.time() - t1

    # 呈現結果
    st.subheader("📊 分析結果呈現")
    st.markdown(
        f"<div class='big-status' style='color:{result['status_color']};'>{result['overall_status']}</div>",
        unsafe_allow_html=True,
    )
    st.caption(
        f"推論引擎：`{result['engine_used']}` | 推論耗時：`{eval_sec:.2f}s` | "
        f"語音合成：`{tts_sec:.2f}s` | 音色：`{voice_choice}` | 語速：`{speech_speed:.2f}x ({rate_str})`, 音高：`{pitch_str}`"
    )

    est_tag = "（AI 依份量估算）" if result.get("is_nutrition_estimated") else ""
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(f"預估總熱量{est_tag}", f"{result['total_calories']} kcal", delta="建議 350~800 kcal")
    m2.metric(f"預估總鈉量{est_tag}", f"{result['total_sodium']} mg", delta="高血壓上限 600 mg", delta_color="inverse")
    m3.metric(
        "鉀含量",
        f"{result['total_potassium']} mg" if result.get("total_potassium") is not None else "AI 動態評估",
    )
    m4.metric(
        "蛋白質",
        f"{result['total_protein']} g" if result.get("total_protein") is not None else "AI 動態評估",
    )

    if result.get("sarcopenia_note"):
        st.info(f"💪 **高齡肌少症防線提醒**：{result['sarcopenia_note']}")

    if result.get("dish_assessments"):
        st.markdown("#### 🍱 逐道菜色即時判定")
        level_style = {
            "red": ("🔴 紅燈禁忌", "#E53E3E"),
            "yellow": ("🟡 黃燈提醒", "#DD6B20"),
            "green": ("🟢 綠燈推薦", "#38A169"),
        }
        cols = st.columns(min(len(result["dish_assessments"]), 3))
        for idx, d in enumerate(result["dish_assessments"]):
            badge, color = level_style.get(d["level"], ("⚪ 評估", "#718096"))
            with cols[idx % len(cols)]:
                st.markdown(
                    f"""
                    <div class="dish-card" style="border-left-color: {color};">
                        <div style="font-size:18px; font-weight:700;">{d['name']} <span style="color:{color}; font-size:15px;">({badge})</span></div>
                        <div style="font-size:15px; margin-top:4px;">{d['reason']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    col_res1, col_res2 = st.columns(2)
    with col_res1:
        st.markdown("#### 【畫面大字圖卡摘要】")
        for a in result["alerts"]:
            st.error(f"🔴 **[急症禁忌]** {a}")
        for c in result["cautions"]:
            st.warning(f"🟡 **[份量與注意]** {c}")
        for p in result["praises"]:
            st.success(f"🟢 **[健康推薦]** {p}")

    with col_res2:
        st.markdown("#### 【語音即時朗讀文字稿】")
        st.info(f"📢 **「{result['speech_text']}」**")

        st.markdown("#### 🔊 語音試聽")
        with open(audio_path, "rb") as f:
            audio_bytes = f.read()
        st.audio(audio_bytes, format="audio/mp3", autoplay=True)
        st.download_button(
            "💾 下載生成之 mp3 語音檔",
            data=audio_bytes,
            file_name=f"{elderly_name}_衛教語音.mp3",
            mime="audio/mp3",
        )

st.markdown("---")
st.caption("國立中正大學《多媒體技術概論》期末專題 - CarePlate 團隊 | 組員 D 個人化飲食建議與語音模組")
