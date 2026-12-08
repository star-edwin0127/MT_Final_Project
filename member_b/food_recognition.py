"""B 組員的操作介面：拍照 → 處理 → 辨識 → 確認 → 匯出。

執行：python -m streamlit run member_b/food_recognition.py
組員串接請用 from member_b import recognize_food, build_meal。
"""

import hashlib
import json
import os
from pathlib import Path
import sys

# 讓「從專案根目錄執行」與 Streamlit 直接載入檔案都能找到 member_b。
root = str(Path(__file__).resolve().parents[1])
if root not in sys.path:
    sys.path.insert(0, root)

from dotenv import load_dotenv
import streamlit as st

from member_b.integration import (
    confirm_dishes, ingredient_labels, to_dietary_meal_data, to_nutrition_input,
)
from member_b.preprocessing import ImageValidationError, prepare_image
from member_b.recognition import FoodRecognizer


def reset_results() -> None:
    """照片或辨識結果換了，就丟棄舊表格、舊確認與重量修改紀錄。"""
    state = st.session_state
    state.candidates = []
    state.result = None
    state.confirmed = None
    state.edited_weights = set()
    state.editor_version += 1


def food_rows(table: list[dict]) -> list[dict]:
    """把畫面欄位轉成共用格式；曾修改過的重量一律標為自行輸入。"""
    foods = []
    for row in table:
        name = str(row.get("Food") or "").strip()
        grams = row.get("Grams")
        if not name and grams is None and not row.get("Chinese") and not row.get("Database"):
            continue
        is_estimate = row.get("_ai") and row.get("_id") not in st.session_state.edited_weights
        food = {
            "name": name,
            "name_zh": str(row.get("Chinese") or "").strip() or None,
            "grams": grams,
            "weight_source": "ai_estimate" if is_estimate else "user_entered",
        }
        if row.get("Database"):
            food["database_name"] = str(row["Database"]).strip()
        foods.append(food)
    return foods


def refresh_names(table: list[dict]) -> None:
    """英文食材改了，重新確認中文與資料庫選擇，不能沿用上一項食材。"""
    changed = False
    for row in table:
        name = str(row.get("Food") or "").strip()
        previous = str(row.get("_label_for") or "").strip()
        if name == previous:
            continue
        row["_label_for"] = name
        if previous:
            row["Chinese"], row["Database"] = "", ""
        if not row.get("Chinese"):
            try:
                row["Chinese"] = ingredient_labels(name)["name"]
            except ValueError:
                row["Chinese"] = ""  # 不知道翻譯時留空，讓使用者填寫。
        changed = True
    if changed:
        state = st.session_state
        for index, row in enumerate(table):
            row["_ai"] = bool(row.get("_ai") and row.get("_id") not in state.edited_weights)
            row["_id"] = index
        state.candidates, state.confirmed = table, None
        state.edited_weights = set()
        state.editor_version += 1
        st.rerun()


def main() -> None:
    """以下五段就是完整流程；只有第 3 段的按鈕會呼叫 AI。"""
    load_dotenv(Path(__file__).with_name(".env"), override=False)
    st.set_page_config(page_title="CarePlate | Ingredient recognition", page_icon="🥣")
    st.title("Ingredient recognition")
    state = st.session_state
    for key, value in {
        "context": None, "candidates": [], "result": None,
        "confirmed": None, "editor_version": 0, "edited_weights": set(),
    }.items():
        if key not in state:
            state[key] = value

    # 1. 取得照片；手動模式不需要照片。
    st.subheader("1. Add a photo")
    mode = st.radio(
        "Input method", ["Camera", "Upload", "Manual"],
        horizontal=True, key="input_mode",
    )
    photo = None
    if mode == "Camera":
        photo = st.camera_input("Take a photo of the whole meal", key="camera")
    elif mode == "Upload":
        photo = st.file_uploader(
            "Choose a meal photo", type=["jpg", "jpeg", "png", "webp"], key="upload",
        )
    image_bytes = photo.getvalue() if photo is not None else b""

    # 2. 先在本機處理與預覽；調整選項不會傳送照片。
    st.subheader("2. Prepare the photo")
    options = {"rotation": 0, "enhance_brightness": False, "crop": None}
    if image_bytes:
        with st.expander("Optional photo adjustments"):
            options["rotation"] = st.selectbox("Clockwise rotation", [0, 90, 180, 270], key="rotation")
            options["enhance_brightness"] = st.checkbox("Improve brightness", key="brightness")
            if st.checkbox("Crop the photo", key="crop_enabled"):
                left, right = st.slider("Horizontal range (%)", 0, 100, (0, 100), key="crop_x")
                top, bottom = st.slider("Vertical range (%)", 0, 100, (0, 100), key="crop_y")
                options["crop"] = (left / 100, top / 100, right / 100, bottom / 100)
    context = hashlib.sha256(image_bytes + json.dumps([mode, options]).encode()).hexdigest()
    if context != state.context:
        reset_results()
        state.context = context
    prepared = None
    if image_bytes:
        try:
            prepared = prepare_image(image_bytes, **options)
            st.image(prepared.jpeg_bytes, caption="Photo to be analyzed", width="stretch")
            for warning in prepared.warnings:
                st.warning(warning)
        except ImageValidationError as error:
            st.error(str(error))
        except Exception:
            st.error("This photo could not be processed. Please choose another image.")
    else:
        st.caption("No photo is needed for manual entry. Otherwise, add a photo above.")

    # 3. 明確按下按鈕才呼叫 API；失敗時顯示真實錯誤，不產生假結果。
    st.subheader("3. Identify ingredients")
    configured = bool(
        os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip()
    )
    if mode == "Manual":
        st.info("Manual entry does not send a photo or call AI.")
    else:
        if not configured:
            st.info("AI recognition is not configured. You can still enter ingredients manually below.")
            with st.expander("Configure AI recognition"):
                st.write("Set GEMINI_API_KEY in member_b/.env, then restart the app.")
        st.caption(
            "Clicking Identify ingredients sends the prepared photo to Google Gemini. "
            "Review its estimates before exporting."
        )
        if st.button(
            "Identify ingredients", type="primary", key="analyze",
            disabled=prepared is None or not configured,
        ):
            reset_results()
            with st.spinner("Identifying ingredients…"):
                try:
                    state.result = FoodRecognizer().recognize(prepared).model_dump(mode="json")
                except Exception:
                    state.result = {
                        "status": "error", "dishes": [],
                        "message": "Recognition failed. Please retry or enter ingredients manually.",
                    }
            if state.result["status"] in ("ok", "uncertain"):
                state.candidates = [
                    {
                        "Food": dish["name"], "Grams": dish.get("estimated_grams"),
                        "Chinese": dish.get("name_zh") or "", "Database": "",
                        "_label_for": dish["name"],
                        "_id": index, "_ai": dish.get("estimated_grams") is not None,
                    }
                    for index, dish in enumerate(state.result.get("dishes", []))
                ]
    if state.result:
        show_message = {"ok": st.success, "uncertain": st.warning, "no_food": st.info, "error": st.error}
        show_message[state.result["status"]](state.result["message"])

    # 4. 表格可增刪列。隱藏欄位由本機建立並鎖定，只用來追蹤重量來源。
    st.subheader("4. Review ingredients and weight")
    st.caption("AI-prefilled weights are estimates, not measured. Every ingredient needs a positive weight in grams.")
    st.caption(
        "Add one ingredient per row, e.g., Egg, Pork, or Chicken. "
        "Split mixed dishes and confirm grams for each ingredient."
    )
    st.caption(
        "Review the Chinese handoff name. Database name is optional: enter only an exact catalog entry you selected. "
        "Renaming an existing ingredient resets its mappings. The final summary stays in English."
    )
    editor_key = f"foods_{state.editor_version}"
    table = st.data_editor(
        state.candidates or [{
            "Food": "", "Grams": None, "Chinese": "", "Database": "",
            "_label_for": "", "_id": None, "_ai": False,
        }],
        column_config={
            "Food": st.column_config.TextColumn("Ingredient", required=True),
            "Grams": st.column_config.NumberColumn("Grams (g)", min_value=0, required=True),
            "Chinese": st.column_config.TextColumn("Chinese handoff name"),
            "Database": st.column_config.TextColumn("Exact database name (optional)"),
            "_id": None, "_ai": None, "_label_for": None,
        },
        disabled=["_id", "_ai", "_label_for"], num_rows="dynamic", hide_index=True,
        key=editor_key, width="stretch",
    )
    # 累積「曾改過」的列；即使之後改回 AI 原值，也仍是 user_entered。
    changes = state.get(editor_key, {}).get("edited_rows", {})
    state.edited_weights.update(int(index) for index, fields in changes.items() if "Grams" in fields)
    refresh_names(table)
    foods = food_rows(table)
    snapshot = json.dumps(foods, sort_keys=True, default=str)
    if state.confirmed and state.confirmed[0] != snapshot:
        state.confirmed = None
    if st.button(
        "Confirm ingredients and weights", type="primary", key="confirm", disabled=not foods,
    ):
        try:
            source = "ai_confirmed" if state.result and state.result.get("dishes") else "manual"
            confirmed = confirm_dishes(foods, source=source)
            state.confirmed = (snapshot, confirmed)
        except ValueError as error:
            state.confirmed = None
            st.error(str(error))

    # 5. 只匯出已確認的清單；總重量由共用 integration 計算。
    st.subheader("5. Export the meal")
    if not state.confirmed:
        st.caption("Confirm the table to see each ingredient, the total weight, and downloads.")
        return
    confirmed = state.confirmed[1]
    meal = to_dietary_meal_data(confirmed)
    st.caption("Confirmed ingredient names and weights")
    for dish in meal["dishes"]:
        st.text(f"{dish['display_name']} — {dish['grams']:g} g")
    st.metric("Total weight", f"{meal['total_grams']:g} g")
    if any(dish["weight_source"] == "ai_estimate" for dish in meal["dishes"]):
        st.caption("The total includes AI estimates. It is not a measured weight.")
    st.download_button(
        "Download meal JSON", json.dumps(meal, ensure_ascii=False, indent=2),
        "meal_record.json", "application/json", key="download_meal", on_click="ignore",
    )
    st.download_button(
        "Download nutrition list", json.dumps(to_nutrition_input(confirmed), ensure_ascii=False, indent=2),
        "nutrition_input.json", "application/json", key="download_nutrition", on_click="ignore",
    )
    with st.expander("View meal JSON"):
        st.json(meal)


if __name__ == "__main__":
    main()
