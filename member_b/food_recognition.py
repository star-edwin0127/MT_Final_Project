"""Member B's standalone, opt-in food-photo recognition interface.

Run from the repository root with ``python -m streamlit run member_b/food_recognition.py``.
Images are processed in memory. Only an explicit recognition click sends the
prepared image to the provider; downloads require a separate human confirmation.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any
from uuid import uuid4

# Streamlit may add only this script's directory to sys.path.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from dotenv import load_dotenv
import streamlit as st

from member_b.integration import (
    confirm_dishes,
    to_dietary_meal_data,
    to_nutrition_input,
)
from member_b.preprocessing import ImageValidationError, PreparedImage, prepare_image
from member_b.recognition import FoodRecognizer


STYLES = """
<style>
  .stApp { background: #f7f5ee; color: #223c31; }
  [data-testid="stHeader"] { background: rgba(247,245,238,.94); }
  [data-testid="stMainBlockContainer"] {
    max-width: 850px; padding-top: 2.2rem; padding-bottom: 4rem;
  }
  html, body, [class*="css"], .stApp {
    font-family: "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", sans-serif;
  }
  .stApp p, .stApp label, .stApp input { font-size: 1.08rem; }
  .stApp h1, .stApp h2, .stApp h3 { color: #244c3b; }
  .stApp h1 { font-size: clamp(1.9rem, 5.5vw, 2.65rem); line-height: 1.3; }
  .meal-eyebrow { color: #54715f; letter-spacing: .12em; font-size: .88rem; }
  .meal-steps {
    background: #e7eee3; border: 1px solid #d1dfcf; border-radius: 14px;
    color: #31533e; padding: .9rem 1.1rem; margin: .7rem 0 1.35rem;
    font-size: 1.05rem; line-height: 1.7;
  }
  .stButton button, .stDownloadButton button {
    min-height: 3.2rem; border-radius: 12px; font-size: 1.08rem;
    border-color: #91aa92;
  }
  .stButton button[kind="primary"], .stDownloadButton button[kind="primary"] {
    background: #2d6549; border-color: #2d6549; color: white;
  }
  .stButton button:focus-visible, .stDownloadButton button:focus-visible {
    outline: 3px solid #ae862d; outline-offset: 3px;
  }
  [data-testid="stTextInput"] input { min-height: 3rem; border-radius: 9px; }
  [data-testid="stVerticalBlockBorderWrapper"] { border-radius: 16px; }
  [data-testid="stRadio"] label { padding: .4rem .2rem; }
  [data-testid="stCaptionContainer"] { color: #536655; }
  @media (max-width: 600px) {
    [data-testid="stMainBlockContainer"] { padding: 1.25rem 1rem 3rem; }
  }
</style>
"""


def _initialise_state() -> None:
    """Keep meal state per browser session, never in a shared image cache."""
    defaults: dict[str, Any] = {
        "mb_context": None,
        "mb_rows": [],
        "mb_result": None,
        "mb_source": "manual",
        "mb_confirmed": None,
        "mb_confirmed_signature": None,
        "mb_input_epoch": 0,
        "mb_notice": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _invalidate_confirmation() -> None:
    """Withdraw both exports whenever a user edits the reviewed meal."""
    st.session_state.mb_confirmed = None
    st.session_state.mb_confirmed_signature = None


def _weight_edited(row_id: str) -> None:
    """An edited value is user-entered, even if the first value came from AI."""
    for row in st.session_state.mb_rows:
        if row["id"] == row_id:
            row["weight_source"] = "user_entered"
            break
    _invalidate_confirmation()


def _forget_row_widgets(row_id: str) -> None:
    for field in ("name", "portion", "grams"):
        st.session_state.pop(f"mb_{field}_{row_id}", None)


def _clear_results() -> None:
    """Discard candidates, editable rows, and their previous confirmation."""
    for row in st.session_state.mb_rows:
        _forget_row_widgets(row["id"])
    st.session_state.mb_rows = []
    st.session_state.mb_result = None
    st.session_state.mb_source = "manual"
    _invalidate_confirmation()


def _format_grams(value: int | float) -> str:
    """Display whole grams without a decimal suffix; preserve other values."""
    return str(int(value)) if float(value).is_integer() else str(value)


def _new_row(name: str = "", **details: Any) -> dict[str, Any]:
    """Prefill a validated AI estimate without treating it as measured weight."""
    estimate = details.get("estimated_grams")
    return {
        "id": uuid4().hex,
        "name": name,
        "portion": "",
        "grams": "" if estimate is None else _format_grams(estimate),
        "weight_source": "user_entered" if estimate is None else "ai_estimate",
        "alternatives": details.get("alternatives", []),
        "visual_notes": details.get("visual_notes", ""),
    }


def _add_row() -> None:
    st.session_state.mb_rows = [*st.session_state.mb_rows, _new_row()]
    _invalidate_confirmation()


def _remove_row(row_id: str) -> None:
    st.session_state.mb_rows = [
        row for row in st.session_state.mb_rows if row["id"] != row_id
    ]
    _forget_row_widgets(row_id)
    _invalidate_confirmation()


def _reset_meal() -> None:
    """Change input widget identities so the old uploaded photo is cleared."""
    _clear_results()
    st.session_state.mb_context = None
    st.session_state.mb_notice = None
    st.session_state.mb_input_epoch += 1
    for key in ("mb_rotation", "mb_brightness", "mb_crop_enabled", "mb_crop_x", "mb_crop_y"):
        st.session_state.pop(key, None)


def _sync_context(fingerprint: str, *, manual: bool = False) -> None:
    """A new source or preprocessing setting cannot reuse an old result."""
    if st.session_state.mb_context == fingerprint:
        return
    had_result = bool(st.session_state.mb_result or st.session_state.mb_rows)
    _clear_results()
    st.session_state.mb_context = fingerprint
    if had_result:
        st.session_state.mb_notice = "輸入方式、照片或處理方式已變更，請重新確認這餐。"
    if manual:
        st.session_state.mb_rows = [_new_row()]


def _fingerprint(mode: str, data: bytes, settings: dict[str, Any]) -> str:
    value = {
        "mode": mode,
        "image": hashlib.sha256(data).hexdigest(),
        "settings": settings,
    }
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _editable_signature() -> str:
    """Tie confirmation to the exact visible fields and current photo."""
    value = {
        "context": st.session_state.mb_context,
        "source": st.session_state.mb_source,
        "rows": [
            {
                field: row.get(field, "")
                for field in ("id", "name", "portion", "grams", "weight_source")
            }
            for row in st.session_state.mb_rows
        ],
    }
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _rows_for_confirmation() -> list[dict[str, Any]]:
    """Require every named food to have known positive grams before export."""
    rows = []
    for index, row in enumerate(st.session_state.mb_rows, start=1):
        name = row["name"].strip()
        portion = row["portion"].strip()
        raw_grams = row["grams"].strip()
        if not name and not portion and not raw_grams:
            continue
        if not raw_grams:
            raise ValueError(f"第 {index} 道食物還沒有公克數。請填寫並確認重量後再匯出。")
        try:
            grams = float(raw_grams)
        except ValueError:
            raise ValueError(f"第 {index} 道食物的重量請填數字，單位為公克。") from None
        if not math.isfinite(grams) or grams <= 0:
            raise ValueError(f"第 {index} 道食物的重量需為大於 0 的公克數。")
        rows.append({
            "name": name,
            "portion": portion or None,
            "grams": grams,
            "weight_source": row.get("weight_source", "user_entered"),
        })
    return rows


def _render_source() -> PreparedImage | None:
    """Read one input, apply optional adjustments, and preview it in memory."""
    st.subheader("1　拍照或選擇照片")
    mode = st.radio(
        "加入餐點的方式",
        ["拍照", "選照片", "手動填寫"],
        horizontal=True,
        key="mb_input_mode",
    )
    if mode == "手動填寫":
        _sync_context("manual", manual=True)
        st.info("直接填寫你吃的菜色。手動模式不會呼叫 AI 或傳送照片。")
        return None

    epoch = st.session_state.mb_input_epoch
    if mode == "拍照":
        st.caption("把餐盤放進畫面，盡量拍到整份餐點。沒有相機也可以切換「選照片」。")
        photo = st.camera_input("拍下這餐", key=f"mb_camera_{epoch}")
    else:
        photo = st.file_uploader(
            "從手機或電腦選一張餐點照片",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=False,
            key=f"mb_upload_{epoch}",
            help="支援 JPEG、PNG、WebP。若照片是 HEIC，請先轉成 JPEG。",
        )

    if photo is None:
        _sync_context(f"{mode}:empty")
        st.caption("加入照片後會顯示預覽；需要時也可以到下方手動新增菜色。")
        return None

    settings: dict[str, Any] = {"rotation": 0, "enhance_brightness": False, "crop": None}
    with st.expander("照片需要調整嗎？（選用）", expanded=False):
        rotation_label = st.selectbox(
            "旋轉照片",
            ["不旋轉", "向右轉 90 度", "旋轉 180 度", "向左轉 90 度"],
            key="mb_rotation",
        )
        settings["rotation"] = {
            "不旋轉": 0, "向右轉 90 度": 90, "旋轉 180 度": 180, "向左轉 90 度": 270,
        }[rotation_label]
        settings["enhance_brightness"] = st.checkbox("照片太暗，稍微調亮", key="mb_brightness")
        if st.checkbox("手動裁切，只保留餐盤範圍", key="mb_crop_enabled"):
            st.caption("拖動兩端決定保留範圍，以下方預覽為準。沒有勾選就保留整張照片。")
            left, right = st.slider("左右保留範圍（%）", 0, 100, (0, 100), key="mb_crop_x")
            top, bottom = st.slider("上下保留範圍（%）", 0, 100, (0, 100), key="mb_crop_y")
            settings["crop"] = (left / 100, top / 100, right / 100, bottom / 100)

    data = photo.getvalue()
    context = _fingerprint(mode, data, settings)
    _sync_context(context)
    try:
        prepared = prepare_image(data, max_dimension=1280, **settings)
    except ImageValidationError as exc:
        st.error(str(exc))
        st.info("請重新拍攝或換一張照片；你也可以切換「手動填寫」。")
        return None
    except Exception:
        # Do not expose image bytes, provider details, or environment values.
        st.error("這張照片暫時無法處理，請換一張 JPEG、PNG 或 WebP 照片。")
        return None

    st.image(prepared.jpeg_bytes, caption="即將辨識的照片", width="stretch")
    for warning in prepared.warnings:
        st.warning(warning)
    return prepared


def _recognize(prepared: PreparedImage) -> None:
    """The sole UI entry to Gemini; called only by the explicit analyze button."""
    _clear_results()
    try:
        # No client is constructed and no API call occurs before this click.
        result = FoodRecognizer().recognize(prepared)
        result_data = result.model_dump(mode="json")
    except Exception:
        result_data = {
            "status": "error", "dishes": [],
            "message": "辨識服務暫時無法使用，請稍後再試，或手動填寫。",
            "error_code": "unexpected_error", "retryable": True,
        }
    st.session_state.mb_result = result_data
    if result_data["status"] in ("ok", "uncertain") and result_data.get("dishes"):
        st.session_state.mb_rows = [
            _new_row(
                dish["name"],
                estimated_grams=dish.get("estimated_grams"),
                alternatives=dish.get("alternatives", []),
                visual_notes=dish.get("visual_notes", ""),
            )
            for dish in result_data["dishes"]
        ]
        st.session_state.mb_source = "ai_confirmed"


def _render_recognition(prepared: PreparedImage | None) -> None:
    """Explain photo sharing and render real success or a useful failure state."""
    if st.session_state.mb_input_mode == "手動填寫":
        return
    st.subheader("2　辨識照片中的食物")
    configured = bool(os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip())
    if not configured:
        st.info("AI 辨識尚未設定。你仍可預覽照片，或在下方手動填寫菜色。")
        with st.expander("啟用 AI 辨識（專案設定）"):
            st.write("在專案的 member_b/.env 設定 GEMINI_API_KEY，然後重新啟動程式。")
            st.code("GEMINI_API_KEY=你的金鑰", language="dotenv")
            st.caption("可參考 member_b/.env.example。金鑰只留在執行環境，不要放進 GitHub。")
    st.caption("按下按鈕後，處理過的照片會傳送至 Google Gemini 做食物辨識。結果仍需你確認。")
    clicked = st.button(
        "開始 AI 辨識", key="mb_analyze", type="primary", width="stretch",
        disabled=prepared is None or not configured,
    )
    if clicked and prepared is not None and configured:
        with st.spinner("正在辨識這份餐點，請稍候…"):
            _recognize(prepared)

    result = st.session_state.mb_result
    if not result:
        return
    status = result["status"]
    message = result.get("message") or ""
    if status == "ok":
        st.success("辨識完成。請逐一確認下方食物與公克數，再儲存這份餐點。")
    elif status == "uncertain":
        st.warning(message or "部分菜色不太確定，請參考候選名稱並自行確認。")
    elif status == "no_food":
        st.info(message or "這張照片沒有辨識到食物，請重拍或手動填寫。")
    else:
        st.error(message or "這次辨識沒有完成，請稍後重試或手動填寫。")
        if result.get("retryable"):
            st.caption("可以再次按「開始 AI 辨識」重試。")


def _render_editor() -> None:
    """Review human-editable candidates and gate exports on confirmation."""
    st.subheader("3　確認這份餐點")
    st.write("逐一確認食物與公克數，漏掉的可以新增。每道食物都有重量後，才能匯出與計算總重量。")
    if st.session_state.mb_source == "manual":
        st.caption("資料來源：手動填寫")
    else:
        st.caption("資料來源：AI 候選食物與粗估重量，等待你確認")

    for index, row in enumerate(st.session_state.mb_rows, start=1):
        row_id = row["id"]
        with st.container(border=True):
            heading, remove = st.columns([3, 1], vertical_alignment="center")
            with heading:
                st.markdown(f"**第 {index} 道菜**")
            with remove:
                st.button("刪除", key=f"mb_remove_{row_id}", on_click=_remove_row, args=(row_id,), width="stretch")
            row["name"] = st.text_input(
                "菜名", value=row["name"], key=f"mb_name_{row_id}",
                placeholder="例如：蒸蛋", max_chars=120, on_change=_invalidate_confirmation,
            )
            if row.get("alternatives"):
                st.text("可能也像：" + "、".join(row["alternatives"]))
            if row.get("visual_notes"):
                st.text("照片線索：" + row["visual_notes"])
            row["portion"] = st.text_input(
                "份量（選填）", value=row["portion"], key=f"mb_portion_{row_id}",
                placeholder="例如：1 碗、半份", max_chars=160, on_change=_invalidate_confirmation,
            )
            row["grams"] = st.text_input(
                "重量（公克，必填）", value=row["grams"], key=f"mb_grams_{row_id}",
                placeholder="例如：60", max_chars=24,
                on_change=_weight_edited, args=(row_id,),
                help="AI 會先粗估，請逐項確認或修改。每道食物都需要重量才能匯出。",
            )
            if row.get("weight_source") == "ai_estimate":
                st.caption("AI 粗估，非秤重。請依實際份量確認或修改。")
            elif row["grams"].strip():
                st.caption("重量來源：自行填寫")
            else:
                st.caption("尚未填寫公克數。補上重量後才能確認與匯出。")

    st.button("新增一道菜", key="mb_add_dish", on_click=_add_row, width="stretch")
    if not st.session_state.mb_rows:
        st.caption("辨識後會在這裡列出菜名，也可以按「新增一道菜」手動記錄。")

    signature = _editable_signature()
    if st.session_state.mb_confirmed_signature != signature:
        _invalidate_confirmation()
    clicked = st.button(
        "確認這份餐點", type="primary", width="stretch", key="mb_confirm_meal",
        disabled=not st.session_state.mb_rows,
    )
    if clicked:
        try:
            confirmed = confirm_dishes(_rows_for_confirmation(), source=st.session_state.mb_source)
        except ValueError as exc:
            _invalidate_confirmation()
            st.error(str(exc))
        else:
            st.session_state.mb_confirmed = confirmed
            st.session_state.mb_confirmed_signature = signature

    if st.session_state.mb_confirmed is None:
        if st.session_state.mb_rows:
            st.caption("確認後才會出現下載按鈕。修改內容、照片或處理方式後，需要重新確認。")
        return

    st.success("這份餐點已確認，可以下載紀錄。")
    meal_data = to_dietary_meal_data(st.session_state.mb_confirmed)
    with st.container(border=True):
        st.markdown("**這餐的食物與重量**")
        for dish in meal_data["dishes"]:
            st.text(f"{dish['name']}　{_format_grams(dish['grams'])} g")
        st.metric("總重量", f"{_format_grams(meal_data['total_grams'])} g")
        if any(dish["weight_source"] == "ai_estimate" for dish in meal_data["dishes"]):
            st.caption("總重量含 AI 粗估值，並非秤重結果。")
        else:
            st.caption("依你確認的公克數加總。")
    st.download_button(
        "下載餐點紀錄 JSON",
        data=json.dumps(meal_data, ensure_ascii=False, indent=2),
        file_name="meal_record.json", mime="application/json",
        key="mb_download_meal", type="primary", width="stretch", on_click="ignore",
    )
    with st.expander("查看確認內容與其他匯出格式"):
        st.json(meal_data)
        st.caption("以下清單包含每道食物與公克數，可交給營養資料模組。AI 粗估的重量仍需留意誤差。")
        st.download_button(
            "下載營養查詢清單 JSON",
            data=json.dumps(to_nutrition_input(st.session_state.mb_confirmed), ensure_ascii=False, indent=2),
            file_name="nutrition_input.json", mime="application/json",
            key="mb_download_nutrition", width="stretch", on_click="ignore",
        )


def main() -> None:
    """Render the three-step capture, recognition, and confirmation flow."""
    load_dotenv(Path(__file__).with_name(".env"), override=False)
    st.set_page_config(page_title="食在安心｜餐點辨識", page_icon="🥣", layout="centered")
    st.markdown(STYLES, unsafe_allow_html=True)
    _initialise_state()
    st.markdown('<div class="meal-eyebrow">食在安心 · 餐點辨識</div>', unsafe_allow_html=True)
    st.title("拍下這餐，一起記下來")
    st.write("拍照或選照片，確認食物與公克數後再儲存。每一步都可以自己調整。")
    st.markdown('<div class="meal-steps">01　加入照片　／　02　辨識食物　／　03　確認餐點</div>', unsafe_allow_html=True)
    prepared = _render_source()
    if st.session_state.mb_notice:
        st.info(st.session_state.mb_notice)
        st.session_state.mb_notice = None
    _render_recognition(prepared)
    st.divider()
    _render_editor()
    if prepared is not None or st.session_state.mb_rows or st.session_state.mb_result:
        st.divider()
        st.button("重新記一餐", key="mb_reset", on_click=_reset_meal, width="stretch")
    st.caption("本程式不會另外儲存照片檔案。下載內容只包含你確認的餐點資料。")


if __name__ == "__main__":
    main()
