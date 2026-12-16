"""
nutrition.py —— 營養分析模組（我負責的部分）
功能：查詢食物、計算熱量與各項營養素、貼標籤、轉成組員 D 的 meal_data 格式。

輸入：組員 B 已把菜色拆成食材，格式 {"name": "豬肉", "portion": "150g", "cooking_method": "滷/蒸/煎/炒/炸"}（份量為字串）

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
            "SELECT name FROM foods WHERE name LIKE ? OR alias_name LIKE ? OR english_name LIKE ? "
            "ORDER BY LENGTH(name) LIMIT ?",
            (f"%{keyword}%", f"%{keyword}%", f"%{keyword}%", limit),
        ).fetchall()
    return [r["name"] for r in rows]


_CJK = re.compile(r"[\u4e00-\u9fff]")


def _english_variants(name: str) -> list[str]:
    """'Bitter_Melon ' -> ['bitter melon']；'eggs' -> ['eggs', 'egg']"""
    base = re.sub(r"[_\-]+", " ", name).strip().lower()
    base = re.sub(r"\s+", " ", base)
    variants = [base]
    if base.endswith("es") and len(base) > 3:
        variants.append(base[:-2])
    if base.endswith("s") and len(base) > 2:
        variants.append(base[:-1])
    return variants


_CHINESE_SYNONYMS = {
    "雞肉": "肉雞",
    "雞腿": "去皮去骨雞腿(肉雞)",
    "雞腿肉": "去皮去骨雞腿(肉雞)",
    "雞排": "雞排(肉雞)",
    "豬肉": "豬後腿肉",
    "豬排": "豬大里肌",
    "白米飯": "白飯",
    "綠色蔬菜": "青江菜(土植)(1月取樣)",
    "深綠色蔬菜": "青江菜(土植)(1月取樣)",
    "葉菜類": "青江菜(土植)(1月取樣)",
    "青菜": "青江菜(土植)(1月取樣)",
    "時蔬": "青江菜(土植)(1月取樣)",
    "豆腐": "傳統豆腐",
    "雞蛋": "土雞蛋",
    "蛋": "土雞蛋",
    "牛奶": "中脂鮮乳",
    "鮮乳": "中脂鮮乳",
}


def _find_by_chinese(conn, name: str):
    name = _CHINESE_SYNONYMS.get(name, name)
    for cond, val in [("name = ?", name), ("name LIKE ?", f"{name}%"),
                      ("name LIKE ?", f"%{name}%"), ("alias_name LIKE ?", f"%{name}%")]:
        row = conn.execute(
            f"SELECT * FROM foods WHERE {cond} ORDER BY LENGTH(name) LIMIT 1", (val,)).fetchone()
        if row is not None:
            return row
    return None


def find_food(name: str) -> Optional[sqlite3.Row]:
    """
    中文名稱：完全相同 > 開頭相同 > 包含 > 俗名；同順位取名稱最短者
    英文名稱（B 傳英文時）：
      1) en_alias 對照表（data/en_alias.csv，優先，避免 rice/pork 這種籠統詞配到奇怪品項）
      2) 食藥署「樣品英文名稱」欄位：完全相同 > 開頭相同 > 包含
    【待：影像辨識組員】最理想是 B 直接輸出中文食材名；英文只是備案
    """
    name = (name or "").strip()
    if not name:
        return None
    with _connect() as conn:
        if _CJK.search(name):
            return _find_by_chinese(conn, name)
        for v in _english_variants(name):
            hit = conn.execute("SELECT chinese FROM en_alias WHERE english = ?", (v,)).fetchone()
            if hit:
                row = _find_by_chinese(conn, hit["chinese"])
                if row is not None:
                    return row
        for v in _english_variants(name):
            for cond, val in [("LOWER(english_name) = ?", v), ("LOWER(english_name) LIKE ?", f"{v}%"),
                              ("LOWER(english_name) LIKE ?", f"%{v}%")]:
                row = conn.execute(
                    f"SELECT * FROM foods WHERE {cond} ORDER BY LENGTH(english_name) LIMIT 1", (val,)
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


# =============================================================================
# 烹調加成（食藥署的是「食材本身」成分，不含烹調時加的油、鹽、醬料）
# =============================================================================
# B 會給五種烹調法：滷、煎、煮、炒、炸（欄位 "cooking" 或 "cooking_method"）

# --- (1) 熱量加成：烹調多吃進去的熱量，用範圍 (最少, 最多) 單位 kcal ---
# ⚠️ 滷 30~80、煮 0 是你給的規則；煎、炒、炸 是我先放的「暫定值」，請你確認或改掉！
COOKING_CALORIE_ADD = {
    "蒸": (0, 0),
    "滷": (30, 80),
    "炒": (90, 135),
    "煎": (45, 90),
    "炸": (100, 300),
    "煮": (0, 0),
}
# 取範圍的哪個值算進 total_calories："low"=最少、"mid"=中間值、"high"=最多
COOKING_CALORIE_MODE = "mid"
# 加成怎麼算："per_item" = 每一筆 B 傳來的品項各加一次；"per_100g" = 依克數按比例（每 100g 加這麼多）
# 【待：影像辨識組員】B 傳來的每一筆是「一道菜」還是「一種食材」？
#   一道菜 → per_item；一種食材（同一道菜拆成多筆、每筆都有烹調法）→ 改 per_100g，避免重複加
COOKING_CALORIE_BASIS = "per_100g"   # B 已把菜拆成食材、每筆都有烹調法 → 按克數加，避免同一道菜重複加

# --- (2) 脂肪、鈉、糖加成（每 100g 食材額外增加量，暫定估計）---
# ⚠️ 暫定估計值，不是官方數據。【待：全組討論】請查資料校正，報告要註明「烹調加成為估計」
COOKING_ADJUST = {
    "炸": {"fat": 13.0, "sodium": 250},
    "煎": {"fat": 6.0,  "sodium": 200},
    "炒": {"fat": 5.5,  "sodium": 300},
    "滷": {"fat": 1.0,  "sodium": 600, "sugar": 3.0},
    "煮": {},
    "蒸": {},
}

# 辨識順序（同時出現時，先比對到的優先）；同義詞統一成五種
_COOKING_ORDER = ["炸", "煎", "紅燒", "滷", "炒", "水煮", "清蒸", "蒸", "燙", "煮"]
_COOKING_CANON = {"紅燒": "滷", "水煮": "煮", "清蒸": "煮", "蒸": "煮", "燙": "煮"}
_COOKING_EN = [("deep fried", "炸"), ("deep-fried", "炸"), ("pan fried", "煎"), ("pan-fried", "煎"),
               ("stir fried", "炒"), ("stir-fried", "炒"), ("fried", "炒"), ("braised", "滷"),
               ("steamed", "煮"), ("boiled", "煮"), ("simmered", "煮")]
# 查食材時，可去掉開頭的烹調詞再試一次（「炒高麗菜」→「高麗菜」）；滷不去，避免「滷肉飯」變「肉飯」
_STRIP_PREFIX = ["清蒸", "紅燒", "水煮", "涼拌", "炸", "煎", "炒", "蒸", "燙", "燉"]


def _calorie_add(cook: Optional[str], grams: float) -> tuple[float, float, float]:
    """回傳 (採用值, 最少, 最多) 的烹調熱量加成；沒有烹調法則 (0,0,0)"""
    lo, hi = COOKING_CALORIE_ADD.get(cook, (0, 0))
    use = {"low": lo, "high": hi}.get(COOKING_CALORIE_MODE, (lo + hi) / 2)
    if COOKING_CALORIE_BASIS == "per_100g":
        k = grams / 100
        return use * k, lo * k, hi * k
    return use, lo, hi


def detect_cooking(name: str, explicit: Optional[str] = None) -> Optional[str]:
    """回傳烹調法（滷/煎/煮/炒/炸）；看不出來回傳 None
    優先用 B 明確給的 cooking 欄位，否則從菜名判斷。同義詞（紅燒、水煮、清蒸…）會歸到五種之一"""
    for text in (explicit, name):
        if not text:
            continue
        t = str(text).strip().lower()
        for kw in _COOKING_ORDER:
            if kw in t:
                return _COOKING_CANON.get(kw, kw)
        for en, canon in _COOKING_EN:
            if en in t:
                return canon
    return None


def _strip_cooking_prefix(name: str) -> str:
    for kw in _STRIP_PREFIX:
        if name.startswith(kw) and len(name) - len(kw) >= 2:
            return name[len(kw):]
    return name


def analyze_dish(name: str, grams: Optional[float] = None, cooking: Optional[str] = None) -> dict:
    """
    分析單一品項，回傳：
      {name, matched, grams, grams_estimated, cooking, seasoning_unknown,
       nutrients, calories_range, calories_added, missing, ingredients}
    cooking：滷/煎/煮/炒/炸 或 None；有烹調法時 nutrients 已加上烹調熱量與油鹽的估計值
    calories_range：(最少, 最多) 含烹調加成的熱量範圍；calories_added：實際加進去的熱量
    seasoning_unknown=True：看不出烹調法，數值只有食材本身，實際油鹽可能更高
    """
    cook = detect_cooking(name, cooking)
    row = find_food(name)
    if row is None:
        stripped = _strip_cooking_prefix(name)
        if stripped != name:
            row = find_food(stripped)
    if row is None:
        return {"name": name, "matched": False, "grams": grams, "grams_estimated": False,
                "cooking": cook, "seasoning_unknown": cook is None,
                "nutrients": None, "calories_range": None, "calories_added": 0,
                "missing": [], "ingredients": []}

    g = grams or DEFAULT_GRAMS
    nut, miss = _nutrients_of(row, g)
    for k, v in COOKING_ADJUST.get(cook, {}).items():
        nut[k] += v * g / 100
    base_cal = nut["calories"]
    add, lo, hi = _calorie_add(cook, g)          # 烹調熱量加成（在算入 total 之前）
    nut["calories"] = base_cal + add
    return {"name": name, "matched": True, "grams": g, "grams_estimated": grams is None,
            "cooking": cook, "seasoning_unknown": cook is None,
            "nutrients": {k: round(v, 2) for k, v in nut.items()},
            "calories_range": (round(base_cal + lo, 1), round(base_cal + hi, 1)),
            "calories_added": round(add, 1),
            "missing": miss, "ingredients": [row["name"]]}


def calc_meal(items: list) -> dict:
    """
    整餐加總。items 格式見 parse_item；dict 可額外帶 "cooking"（或 "cooking_method"）。
    回傳 {"total": {...}, "calories_range": (最少, 最多), "dishes": [...], "not_found": [...]}
    """
    total = {n: 0.0 for n in NUTRIENTS}
    cal_lo = cal_hi = 0.0
    dishes, not_found = [], []
    for item in items:
        name, grams = parse_item(item)
        if not name:
            continue
        cooking = None
        if isinstance(item, dict):
            cooking = item.get("cooking") or item.get("cooking_method")
        info = analyze_dish(name, grams, cooking)
        dishes.append(info)
        if not info["matched"]:
            not_found.append(name)
            continue
        for n in NUTRIENTS:
            total[n] += info["nutrients"][n]
        cal_lo += info["calories_range"][0]
        cal_hi += info["calories_range"][1]
    return {"total": {k: round(v, 2) for k, v in total.items()},
            "calories_range": (round(cal_lo, 1), round(cal_hi, 1)),
            "dishes": dishes, "not_found": not_found}


def tag_attributes(nutrients: dict, cooking: Optional[str] = None) -> list[str]:
    """依營養數值與烹調法貼標籤（字串須與組員 D 的 attributes 比對字一致）"""
    tags = [tag for tag, (key, th) in TAG_THRESHOLDS.items() if nutrients.get(key, 0) > th]
    if cooking == "炸":
        tags.append("油炸")            # D 的高血脂規則會比對「油炸」
    return tags


# =============================================================================
# 給組員 D 的轉接介面
# =============================================================================
NOTE_RAW = "只有食材本身的成分，未含烹調用油與調味，實際油脂和鈉可能更高"
NOTE_COOKED = "已加入「{c}」烹調的熱量與油鹽估計值（非精確數字）"


def build_meal_data(items: list, allow_partial: bool = False) -> dict:
    """
    產生可直接丟給 DietaryAdvisor.evaluate_meal(profile, meal_data) 的 dict。

    重點 1：若有品項查不到，總量會被低估。D 的程式會把 total_* 當成「已知值」而不再估算，
    所以預設 (allow_partial=False) 此時 total_* 設為 None，讓 D 的 AI 自行估算整餐。
    重點 2：資料庫只有食材成分。每道菜會附 note 說明「是否含烹調油鹽」；D 的 AI 會把
    dishes 整份讀進去，看到 note 就知道數字可能偏低。
    【待：組員D】確認 total 為 None 代表「未提供」；以及 seasoning_unknown=True 時的處理
    【待：組員D】普林：本模組不提供 purine 欄位，痛風判斷由 D 的關鍵字/AI 處理
    """
    meal = calc_meal(items)
    partial = bool(meal["not_found"])
    send_totals = (not partial) or allow_partial
    t = meal["total"]

    dishes = []
    for idx, d in enumerate(meal["dishes"]):
        entry: dict = {"name": d["name"]}
        if idx < len(items) and isinstance(items[idx], dict) and items[idx].get("display_name"):
            entry["display_name"] = str(items[idx]["display_name"]).strip()
        if d["grams"] and not d["grams_estimated"]:
            entry["portion"] = f"{round(d['grams'])}g"
        if d["cooking"]:
            entry["cooking"] = d["cooking"]
        if d["matched"]:
            entry["attributes"] = tag_attributes(d["nutrients"], d["cooking"])
            if send_totals:   # 部分查不到時不傳單道鈉，避免 D 自動加總出低估值
                entry["sodium"] = d["nutrients"]["sodium"]
            entry["note"] = NOTE_RAW if d["seasoning_unknown"] else NOTE_COOKED.format(c=d["cooking"])
        dishes.append(entry)

    def pick(key):
        return t[key] if send_totals else None

    matched = [d for d in meal["dishes"] if d["matched"]]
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
        "seasoning_unknown": any(d["seasoning_unknown"] for d in matched),   # 有品項看不出烹調法
        "cooking_adjusted": any(d["cooking"] for d in matched),              # 數值含烹調估計
        "total_calories_range": meal["calories_range"] if send_totals else None,  # 含烹調的熱量 (最少, 最多)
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
    【待：影像辨識組員】B 的 integration.py 實際欄位名稱若不是 name/grams，改這裡即可
    """
    items = b_data.get("dishes", []) if isinstance(b_data, dict) else list(b_data or [])
    meal = build_meal_data(items, allow_partial=allow_partial)
    meal["ai_estimated_weight"] = any(
        isinstance(i, dict) and i.get("weight_source") == "ai_estimate" for i in items)
    return meal
