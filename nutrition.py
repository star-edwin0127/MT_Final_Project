"""
nutrition.py —— 營養分析模組（我負責的部分）
功能：查詢食物、計算熱量與各項營養素、貼標籤、轉成組員 D 的 meal_data 格式。

標記說明：
  【待：影像辨識組員】 需要負責辨識的組員確認輸入格式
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

# 若辨識組員只給菜名、沒有克數，且資料庫也沒有該菜的 recipe，預設用這個份量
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


def find_food(name: str) -> Optional[sqlite3.Row]:
    """比對順序：完全相同 > 開頭相同 > 包含 > 俗名；同順位取名稱最短者"""
    patterns = [("name = ?", name), ("name LIKE ?", f"{name}%"),
                ("name LIKE ?", f"%{name}%"), ("alias_name LIKE ?", f"%{name}%")]
    with _connect() as conn:
        for cond, val in patterns:
            row = conn.execute(
                f"SELECT * FROM foods WHERE {cond} ORDER BY LENGTH(name) LIMIT 1", (val,)
            ).fetchone()
            if row is not None:
                return row
    return None


def get_recipe(dish: str) -> list[tuple[str, float]]:
    """菜名 -> [(食材, 克數)]；找不到回傳 []"""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT ingredient, grams FROM dish_recipe WHERE dish = ?", (dish,)).fetchall()
        if not rows:  # 辨識名稱可能較長，例如「招牌滷肉飯」包含「滷肉飯」
            keys = conn.execute(
                "SELECT DISTINCT dish FROM dish_recipe WHERE ? LIKE '%' || dish || '%' "
                "ORDER BY LENGTH(dish) DESC LIMIT 1", (dish,)).fetchone()
            if keys:
                rows = conn.execute(
                    "SELECT ingredient, grams FROM dish_recipe WHERE dish = ?",
                    (keys["dish"],)).fetchall()
    return [(r["ingredient"], float(r["grams"])) for r in rows]


def is_high_purine(*names: str) -> bool:
    """菜名或食材名含高普林關鍵字 -> True（給組員 D 的痛風判斷）"""
    with _connect() as conn:
        kws = [r["keyword"] for r in conn.execute("SELECT keyword FROM high_purine")]
    return any(kw in n for kw in kws for n in names if n)


# =============================================================================
# 輸入解析
# =============================================================================
def parse_item(item: Any) -> tuple[str, Optional[float]]:
    """
    把各種輸入格式統一成 (菜名, 克數或None)。支援：
      "滷肉飯"                              只有菜名
      ("滷肉飯", 200)                       菜名 + 克數
      {"name": "滷肉飯", "grams": 200}      dict
      {"name": "滷肉飯", "portion": "150g"} 份量字串
    【待：影像辨識組員】確認實際會傳哪一種格式；若與上面不同，只需改這個函式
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
            grams = m.group(1) if m else None   # 「半碗」「兩大碗」等 -> 先不解析，交給預設份量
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


def analyze_dish(name: str, grams: Optional[float] = None) -> dict:
    """
    分析單一菜色，回傳：
      {name, matched, source("recipe"/"db"/None), grams, nutrients, missing, ingredients}
    ingredients 給【待：過敏組員】做過敏原比對用（食材名稱清單）
    """
    total = {n: 0.0 for n in NUTRIENTS}
    missing_all: set[str] = set()

    # 1) 先查 recipe（複合菜色，如滷肉飯）
    recipe = get_recipe(name)
    if recipe:
        base = sum(g for _, g in recipe)
        scale = (grams / base) if grams else 1.0
        used, ingredients = 0.0, []
        for ing, g in recipe:
            row = find_food(ing)
            if row is None:
                continue
            nut, miss = _nutrients_of(row, g * scale)
            for n in NUTRIENTS:
                total[n] += nut[n]
            missing_all.update(miss)
            used += g * scale
            ingredients.append(row["name"])
        if ingredients:
            return {"name": name, "matched": True, "source": "recipe",
                    "grams": round(used, 1),
                    "nutrients": {k: round(v, 2) for k, v in total.items()},
                    "missing": sorted(missing_all), "ingredients": ingredients}

    # 2) 再查單一食材
    row = find_food(name)
    if row is not None:
        g = grams or DEFAULT_GRAMS
        nut, miss = _nutrients_of(row, g)
        return {"name": name, "matched": True, "source": "db", "grams": g,
                "nutrients": {k: round(v, 2) for k, v in nut.items()},
                "missing": miss, "ingredients": [row["name"]]}

    # 3) 查不到
    return {"name": name, "matched": False, "source": None, "grams": grams,
            "nutrients": None, "missing": [], "ingredients": []}


def calc_meal(items: list) -> dict:
    """
    整餐加總。items 格式見 parse_item。
    回傳 {"total": {...}, "dishes": [analyze_dish結果...], "not_found": [菜名...]}
    """
    total = {n: 0.0 for n in NUTRIENTS}
    dishes, not_found = [], []
    for item in items:
        name, grams = parse_item(item)
        if not name:
            continue
        info = analyze_dish(name, grams)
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

    重點：若有菜色查不到，總量會被低估。D 的程式會把 total_* 當成「已知值」而不再估算，
    所以預設 (allow_partial=False) 此時 total_* 設為 None，讓 D 的 AI 自行估算整餐。
    【待：組員D】確認這個做法（total 為 None 代表「未提供」）是否符合他的預期。
    """
    meal = calc_meal(items)
    partial = bool(meal["not_found"])
    send_totals = (not partial) or allow_partial
    t = meal["total"]

    dishes = []
    for d in meal["dishes"]:
        entry: dict = {"name": d["name"]}
        if d["grams"]:
            entry["portion"] = f"{round(d['grams'])}g"
        if d["matched"]:
            entry["attributes"] = tag_attributes(d["nutrients"])
            if send_totals:   # 部分查不到時不傳單道鈉，避免 D 自動加總出低估值
                entry["sodium"] = d["nutrients"]["sodium"]
            if is_high_purine(d["name"], *d["ingredients"]):
                entry["purine"] = "高"
        elif is_high_purine(d["name"]):
            entry["purine"] = "高"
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
        "detail": meal,
    }


# =============================================================================
# 老人每日參考值與占比（給介面顯示「今天吃了多少%」）
# =============================================================================
# ⚠️ 以下為示意值，報告前請對照衛福部國健署「國人膳食營養素參考攝取量 (DRIs)」確認並註明出處
# 【待：全組討論】請確認是否由我加入性別/年齡/活動量個人化，或統一用一組值
DAILY_TARGET_DEFAULT = {"calories": 1800, "protein": 60, "fat": 60,
                        "sugar": 50, "sodium": 2400, "potassium": 3000}


def get_daily_targets(conditions: Optional[list[str]] = None) -> dict:
    """依慢性病調整每日上限。conditions 與組員 D 的 profile['conditions'] 相同格式"""
    t = dict(DAILY_TARGET_DEFAULT)
    conds = conditions or []
    has = lambda *kws: any(k in c for c in conds for k in kws)
    if has("高血壓", "腎"):
        t["sodium"] = 1500          # 【待確認】依高血壓/腎臟病衛教資料
    if has("腎"):
        t["potassium"] = 2000       # 【待確認】腎臟病限鉀需依醫囑
    if has("糖尿", "血糖"):
        t["sugar"] = 25             # 【待確認】
    return t


def check_limits(total: dict, conditions: Optional[list[str]] = None) -> dict:
    """回傳 {營養素: 占每日上限的百分比}；>100 代表超標。【待：介面組員】可用來畫進度條"""
    targets = get_daily_targets(conditions)
    return {k: round(total.get(k, 0) / v * 100, 1) for k, v in targets.items() if k in total}


# =============================================================================
# 報告用圖表（選用，需 matplotlib）
# =============================================================================
def plot_meal(total: dict, conditions=None, save_path: str = "meal_chart.png") -> str:
    """畫「這餐占每日上限百分比」長條圖，存成圖片。【待：介面組員】決定是否直接嵌入 App"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "PingFang TC", "Noto Sans CJK TC", "Arial Unicode MS"]
    plt.rcParams["axes.unicode_minus"] = False
    pct = check_limits(total, conditions)
    labels = {"calories": "熱量", "protein": "蛋白質", "fat": "脂肪",
              "sugar": "糖", "sodium": "鈉", "potassium": "鉀"}
    keys = list(pct)
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.bar([labels[k] for k in keys], [pct[k] for k in keys],
           color=["#E53E3E" if pct[k] > 100 else "#38A169" for k in keys])
    ax.axhline(100, ls="--", color="gray")
    ax.set_ylabel("占每日上限 %")
    ax.set_title("這餐營養占比")
    fig.tight_layout()
    fig.savefig(save_path, dpi=150)
    plt.close(fig)
    return save_path
