"""
build_db.py —— 營養分析模組：建立 food.db（SQLite）
用法：python build_db.py [食藥署CSV路徑]
      不給路徑時，使用 data/food_raw.csv；若不存在則用示範資料 food_raw_SAMPLE.csv

資料表：
  foods   每 100g 的營養素（來源：食藥署「台灣食品成分資料庫」）
"""
import os
import sys
import sqlite3
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "food.db")
DATA_DIR = os.path.join(BASE_DIR, "data")

# 內部欄位 -> 原始 CSV 欄位「開頭關鍵字」（依序嘗試，用開頭比對，避免 (g)/(mg) 單位寫法不同而對不上）
# ⚠️ 下載食藥署檔案後，如果欄位名稱不同，只要改這裡
COLUMN_KEYWORDS = {
    "name": ["樣品名稱"],
    "category": ["食品分類"],
    "alias_name": ["俗名"],
    "calories": ["修正熱量", "熱量"],   # 優先用「修正熱量」，沒有才用「熱量」
    "protein": ["粗蛋白"],
    "fat": ["粗脂肪"],
    "sat_fat": ["飽和脂肪"],
    "carb": ["總碳水化合物"],
    "fiber": ["膳食纖維"],
    "sugar": ["糖質總量", "糖"],
    "sodium": ["鈉"],
    "potassium": ["鉀"],
    "calcium": ["鈣"],
    "phosphorus": ["磷"],
}
NUMERIC = ["calories", "protein", "fat", "sat_fat", "carb", "fiber",
           "sugar", "sodium", "potassium", "calcium", "phosphorus"]


def find_column(columns, keywords):
    for kw in keywords:
        for col in columns:
            if str(col).strip().startswith(kw):
                return col
    return None


def load_foods(csv_path):
    df = pd.read_csv(csv_path, encoding="utf-8-sig", skiprows=1)
    out = pd.DataFrame()
    for key, kws in COLUMN_KEYWORDS.items():
        col = find_column(df.columns, kws)
        if col is None:
            print(f"[警告] 找不到欄位「{key}」（關鍵字 {kws}），該欄位將全為空值")
            out[key] = None
        else:
            out[key] = df[col]
    out = out.dropna(subset=["name"])
    out["name"] = out["name"].astype(str).str.strip()
    out = out.drop_duplicates(subset=["name"])
    # 缺值保持 NULL（缺資料 ≠ 0），計算時再處理並回報「缺哪些營養素」
    for c in NUMERIC:
        out[c] = pd.to_numeric(out[c], errors="coerce")
    return out


def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(DATA_DIR, "food_raw.csv")
    if not os.path.exists(csv_path):
        csv_path = os.path.join(DATA_DIR, "food_raw_SAMPLE.csv")
        print(f"[提示] 找不到正式資料，改用示範資料：{csv_path}（數值非官方，僅供測試）")

    foods = load_foods(csv_path)

    with sqlite3.connect(DB_PATH) as conn:
        foods.to_sql("foods", conn, if_exists="replace", index=False)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_food_name ON foods(name)")

    print(f"完成：foods {len(foods)} 筆 -> {DB_PATH}")


if __name__ == "__main__":
    main()
