"""
nutrition.py —— 營養分析模組（我負責的部分）
功能：查詢食物、計算熱量與各項營養素、貼標籤、轉成組員 D 的 meal_data 格式。

輸入：組員 B 已把菜色拆成食材，格式 {"name": "豬肉", "portion": "150g"}（份量為字串）

標記說明：
  【待：影像辨識組員】 需要負責辨識的組員確認
  【待：過敏組員】     需要過敏組員確認/串接
  【待：組員D】        需要建議引擎組員確認
  【待：介面組員】     需要介面組員確認
  【待：全組討論】     需要全組一起決定
"""
import os
import re
import sqlite3
from typing import Any, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "food.db")

NUTRIENTS = ["calories", "protein", "fat", "sat_fat", "carb", "fiber",
             "sugar", "sodium", "potassium", "calcium", "phosphorus"]

# 單位：calories=kcal、protein/fat/sat_fat/carb/fiber/sugar=g、sodium/potassium/calcium/phosphorus=mg
# 與組員 D 的 total_calories(kcal)/total_sodium(mg)/total_potassium(mg)/total_sugar(g)/total_protein(g) 一致

# B 的 portion 解析不出克數（例如「半碗」）或沒給時，預設用這個份量
# 【待：影像辨識組員】B 的 portion 是否一定是「數字+g」？若會出現「半碗」等，要約定換算方式
# 【待：全組討論】預設份量要怎麼定？
DEFAULT_GRAMS = 100

# 標籤閾值（每道菜，單位同上）。標籤字串必須與組員 D 的 attributes 比對字串一致
# 【待：組員D】確認他想要的標籤清單與閾值；【待：全組討論】請營養相關資料佐證後調整
# 還未完成！！！！
TAG_THRESHOLDS = {
    "高鈉": ("sodium", 400),
    "高鉀": ("potassium", 400),
    "含糖": ("sugar", 10),
    "高纖": ("fiber", 3),
    "優質蛋白": ("protein", 10),
    "高脂": ("fat", 15),
}


# =============================================================================
# 資料庫查詢
# =============================================================================
def _connect():
    if not os.path.exists(DB_PATH):
        raise FileNotFoundError("找不到 food.db，請先執行 python build_db.py")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def search_food(keyword: str, limit: int = 10) -> list[str]:
    """模糊搜尋食物名稱（給介面做搜尋/自動完成用）"""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT name FROM foods WHERE name LIKE ? OR alias_name LIKE ? "
            "ORDER BY LENGTH(name) LIMIT ?",
            (f"%{keyword}%", f"%{keyword}%", limit),
        ).fetchall()
    return [r["name"] for r in rows]


def find_food(name: str, *, exact: bool = False) -> Optional[sqlite3.Row]:
    """比對順序：完全相同 > 開頭相同 > 包含 > 俗名；同順位取名稱最短者
    exact=True 僅接受正式名稱，避免把 B 的泛稱「蛋」誤配到加工食品。"""
    patterns = [("name = ?", name)]
    if not exact:
        patterns += [("name LIKE ?", f"{name}%"), ("name LIKE ?", f"%{name}%"),
                     ("alias_name LIKE ?", f"%{name}%")]
    with _connect() as conn:
        for cond, val in patterns:
            row = conn.execute(
                f"SELECT * FROM foods WHERE {cond} ORDER BY LENGTH(name) LIMIT 1", (val,)
            ).fetchone()
            if row is not None:
                return row
    return None


# =============================================================================
# 輸入解析
# =============================================================================
def parse_item(item: Any) -> tuple[str, Optional[float]]:
    """
    把輸入統一成 (食材名, 克數或None)。主要格式（B 的輸出）：
      {"name": "豬肉", "portion": "150g"}
    也相容：
      "豬肉"、("豬肉", 150)、{"name": "豬肉", "grams": 150}
    portion 解析不出數字+g/克/公克時，克數回傳 None（之後會用預設份量並標記為估計值）
    """
    if isinstance(item, str):
        return item.strip(), None
    if isinstance(item, (tuple, list)) and item:
        grams = float(item[1]) if len(item) > 1 and item[1] not in (None, "") else None
        return str(item[0]).strip(), grams
    if isinstance(item, dict):
        name = str(item.get("name", "")).strip()
        grams = item.get("grams")
        if grams in (None, "") and item.get("portion"):
            m = re.search(r"(\d+(?:\.\d+)?)\s*(?:g|克|公克)", str(item["portion"]), re.I)
            grams = m.group(1) if m else None
        return name, float(grams) if grams not in (None, "") else None
    raise ValueError(f"無法解析的輸入：{item!r}")


# =============================================================================
# 核心計算
# =============================================================================
def _nutrients_of(row, grams: float) -> tuple[dict, list[str]]:
    ratio = grams / 100
    result, missing = {}, []
    for n in NUTRIENTS:
        v = row[n]
        if v is None or v != v:      # NULL / NaN
            result[n] = 0.0
            missing.append(n)
        else:
            result[n] = float(v) * ratio
    return result, missing


def analyze_dish(name: str, grams: Optional[float] = None, *, exact: bool = False) -> dict:
    """
    分析單一食材，回傳：
      {name, matched, grams, grams_estimated, nutrients, missing, ingredients}
    grams_estimated=True 表示克數是用預設值（DEFAULT_GRAMS）估的
    ingredients 給【待：過敏組員】做過敏原比對用（資料庫中比對到的正式名稱）
    """
    row = find_food(name, exact=exact)
    if row is None:
        return {"name": name, "matched": False, "grams": grams, "grams_estimated": False,
                "nutrients": None, "missing": [], "ingredients": []}
    g = grams or DEFAULT_GRAMS
    nut, miss = _nutrients_of(row, g)
    return {"name": name, "matched": True, "grams": g, "grams_estimated": grams is None,
            "nutrients": {k: round(v, 2) for k, v in nut.items()},
            "missing": miss, "ingredients": [row["name"]]}


def calc_meal(items: list) -> dict:
    """
    整餐加總。items 為 B 拆出的食材清單（格式見 parse_item）。
    回傳 {"total": {...}, "dishes": [analyze_dish結果...], "not_found": [食材名...]}
    """
    total = {n: 0.0 for n in NUTRIENTS}
    dishes, not_found = [], []
    for item in items:
        name, grams = parse_item(item)
        if not name:
            continue
        bilingual = isinstance(item, dict) and ("display_name" in item or "database_name" in item)
        lookup_name = item.get("database_name", name) if bilingual else name
        lookup_name = lookup_name.strip() if isinstance(lookup_name, str) else ""
        info = analyze_dish(lookup_name, grams, exact=bilingual)
        if bilingual:
            info["name"] = name  # 保留中文食材泛稱；正式比對結果已記在 ingredients。
            for key in ("display_name", "database_name", "weight_source"):
                if key in item:
                    info[key] = item[key]
        dishes.append(info)
        if not info["matched"]:
            not_found.append(name)
            continue
        for n in NUTRIENTS:
            total[n] += info["nutrients"][n]
    return {"total": {k: round(v, 2) for k, v in total.items()},
            "dishes": dishes, "not_found": not_found}


def tag_attributes(nutrients: dict) -> list[str]:
    """依營養數值貼標籤（字串須與組員 D 的 attributes 比對字一致）"""
    return [tag for tag, (key, th) in TAG_THRESHOLDS.items() if nutrients.get(key, 0) > th]


# =============================================================================
# 給組員 D 的轉接介面
# =============================================================================
def build_meal_data(items: list, allow_partial: bool = False) -> dict:
    """
    產生可直接丟給 DietaryAdvisor.evaluate_meal(profile, meal_data) 的 dict。

    重點：若有食材查不到，總量會被低估。D 的程式會把 total_* 當成「已知值」而不再估算，
    所以預設 (allow_partial=False) 此時 total_* 設為 None，讓 D 的 AI 自行估算整餐。
    【待：組員D】確認這個做法（total 為 None 代表「未提供」）是否符合他的預期。
    【待：組員D】普林：本模組不提供 purine 欄位，痛風判斷由 D 的關鍵字/AI 處理
    """
    meal = calc_meal(items)
    partial = bool(meal["not_found"])
    send_totals = (not partial) or allow_partial
    t = meal["total"]

    dishes = []
    for d in meal["dishes"]:
        entry: dict = {"name": d["name"]}
        bilingual = "display_name" in d or "database_name" in d
        if bilingual:
            for key in ("display_name", "database_name", "weight_source"):
                if key in d:
                    entry[key] = d[key]
        if d["grams"] and not d["grams_estimated"]:
            if bilingual:
                entry["grams"] = d["grams"]
                entry["portion"] = f"{d['grams']}g"
            else:
                entry["portion"] = f"{round(d['grams'])}g"
        if d["matched"]:
            entry["attributes"] = tag_attributes(d["nutrients"])
            if send_totals:   # 部分查不到時不傳單道鈉，避免 D 自動加總出低估值
                entry["sodium"] = d["nutrients"]["sodium"]
        dishes.append(entry)

    def pick(key):
        return t[key] if send_totals else None

    return {
        "dishes": dishes,
        "total_calories": pick("calories"),
        "total_sodium": pick("sodium"),
        "total_potassium": pick("potassium"),
        "total_sugar": pick("sugar"),
        "total_protein": pick("protein"),
        # 以下為額外欄位，D 會忽略；給介面/報告使用
        "not_found": meal["not_found"],
        "is_partial": partial,
        "has_estimated_portion": any(d["grams_estimated"] for d in meal["dishes"]),
        "detail": meal,
    }


# =============================================================================
# 串接組員 B（member_b/food_recognition.py）
# =============================================================================
def build_meal_data_from_b(b_data: Any, allow_partial: bool = False) -> dict:
    """
    直接吃 B 確認後的輸出，回傳 D 要的 meal_data。支援兩種 B 的匯出：
      to_dietary_meal_data(...) -> {"dishes": [{"name","grams","weight_source",...}], "total_grams": ...}
      to_nutrition_input(...)   -> [{"name","grams",...}, ...]
    額外欄位 ai_estimated_weight=True 代表至少一項重量是 AI 粗估（非使用者秤重/自填）。
    新版 B 的 name 是中文、display_name 是英文；僅使用正式名稱精確比對。
    有 database_name 時使用該人工選定品項；查不到則保持 not_found，不改猜其他食品。
    """
    items = b_data.get("dishes", []) if isinstance(b_data, dict) else list(b_data or [])
    meal = build_meal_data(items, allow_partial=allow_partial)
    meal["ai_estimated_weight"] = any(
        isinstance(i, dict) and i.get("weight_source") == "ai_estimate" for i in items)
    return meal
