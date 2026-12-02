"""
CarePlate (食在安心) - 組員 D 模組自動化測試與功能驗證
檔案：test_demo.py
執行方式：python test_demo.py

驗證項目：
1. 組員 B+C 完整結構化資料輸入 -> Gemini 即時推論 + 臨床安全護欄 + Edge-TTS 慢速語音檔輸出
2. 真實世界「無標籤純菜名」即時 API 判斷（測試慢性腎臟病 + 楊桃汁/香蕉，絕非寫死關鍵字）
3. 真實世界「自訂過敏原/病史」即時 API 判斷（測試糖尿病 + 對蝦蟹過敏）
4. 健康均衡餐點綠燈驗證
5. 離線備案模式 (use_ai=False) 切換與慢性腎臟病規則驗證
"""

import os
import sys
import time
from dietary_advisor import DietaryAdvisor

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")


def print_result(title: str, result: dict, elapsed: float) -> None:
    print(f"\n{'=' * 64}")
    print(f"{title}（耗時 {elapsed:.2f}s）")
    print(f"{'=' * 64}")
    print(f"總體評估：{result['overall_status']}")
    print(f"推論引擎：{result['engine_used']}")
    print(f"熱量/鈉量：{result['total_calories']} kcal / {result['total_sodium']} mg")
    if result.get("sarcopenia_note"):
        print(f"肌少症防線：{result['sarcopenia_note']}")
    if result.get("dish_assessments"):
        print("逐道菜判定：")
        for d in result["dish_assessments"]:
            print(f"  - [{d['level'].upper()}] {d['name']}：{d['reason']}")
    if result["alerts"]:
        print("🔴 紅燈急症禁忌：")
        for a in result["alerts"]:
            print(f"  - {a}")
    if result["cautions"]:
        print("🟡 黃燈提醒：")
        for c in result["cautions"]:
            print(f"  - {c}")
    if result["praises"]:
        print("🟢 綠燈推薦：")
        for p in result["praises"]:
            print(f"  - {p}")
    print(f"📢 語音朗讀稿：「{result['speech_text']}」")


def main():
    print("=" * 64)
    print("CarePlate 智慧飲食守護助理 - 組員 D 模組全面自動化驗證")
    print("=" * 64)

    advisor = DietaryAdvisor(use_ai=True, voice="zh-TW-HsiaoChenNeural", speech_rate="-15%")
    assert advisor.genai_client is not None, "未偵測到有效的 GEMINI_API_KEY，請確認 .env 設定！"
    print("✅ 成功初始化 Gemini Client（啟用真實世界即時 API 判斷模式）")

    # -------------------------------------------------------------------------
    # 測試 1：組員 B/C 完整資料（高血壓 + 痛風 -> 必為紅燈 + 生成語音檔）
    # -------------------------------------------------------------------------
    t0 = time.time()
    res1 = advisor.evaluate_meal(
        elderly_profile={"name": "王阿公", "conditions": ["高血壓", "痛風"]},
        meal_data={
            "total_calories": 720,
            "total_sodium": 1250,
            "total_protein": 24,
            "dishes": [
                {"name": "滷肉飯", "attributes": ["高GI", "高脂"], "sodium": 400, "purine": "中"},
                {"name": "老母雞燉筍乾肉湯", "attributes": ["醃漬物", "高鈉", "高普林"], "sodium": 650, "purine": "高"},
                {"name": "清炒高麗菜", "attributes": ["高纖", "深綠蔬菜"], "sodium": 200, "purine": "低"},
            ],
        },
    )
    print_result("[測試 1] 組員 B/C 結構化資料（高血壓 + 痛風）", res1, time.time() - t0)
    assert res1["overall_level"] == "red", f"測試 1 應為紅燈，實際為 {res1['overall_level']}"
    assert "Gemini" in res1["engine_used"], "測試 1 應使用 Gemini 即時推論"

    output_audio = os.path.join(os.path.dirname(os.path.abspath(__file__)), "advice_sample.mp3")
    t_tts = time.time()
    advisor.generate_voice(res1["speech_text"], output_audio)
    assert os.path.exists(output_audio) and os.path.getsize(output_audio) > 1000, "語音檔生成失敗或為空"
    print(f"✅ Edge-TTS 0.85x 慢速語音檔生成成功（{time.time() - t_tts:.2f}s, {os.path.getsize(output_audio)} bytes）：{output_audio}")

    # -------------------------------------------------------------------------
    # 測試 2：真實世界「純菜名無標籤」即時判斷（慢性腎臟病 + 楊桃汁/香蕉）
    # -------------------------------------------------------------------------
    t0 = time.time()
    res2 = advisor.evaluate_meal(
        elderly_profile={"name": "陳奶奶", "conditions": ["慢性腎臟病"]},
        meal_data={"dishes": ["楊桃汁", "香蕉", "白飯配清蒸高麗菜"]},
    )
    print_result("[測試 2] 無標籤純菜名即時判斷（慢性腎臟病 + 楊桃汁/香蕉）", res2, time.time() - t0)
    assert res2["overall_level"] == "red", f"測試 2（腎病喝楊桃汁）必須為紅燈，實際為 {res2['overall_level']}"
    assert res2["total_calories"] > 0, "無提供熱量時 Gemini 應自動估算合理熱量"

    # -------------------------------------------------------------------------
    # 測試 3：真實世界「自訂過敏原」即時判斷（糖尿病 + 對蝦蟹過敏）
    # -------------------------------------------------------------------------
    t0 = time.time()
    res3 = advisor.evaluate_meal(
        elderly_profile={"name": "林阿伯", "conditions": ["糖尿病", "對蝦蟹過敏"]},
        meal_data={"dishes": ["鮮蝦粉絲煲", "燙青花菜", "全糖珍珠奶茶"]},
    )
    print_result("[測試 3] 自訂過敏原即時判斷（糖尿病 + 對蝦蟹過敏）", res3, time.time() - t0)
    assert res3["overall_level"] == "red", f"測試 3（蝦蟹過敏吃鮮蝦）必須為紅燈，實際為 {res3['overall_level']}"

    # -------------------------------------------------------------------------
    # 測試 4：均衡健康餐點 -> 綠燈讚美
    # -------------------------------------------------------------------------
    t0 = time.time()
    res4 = advisor.evaluate_meal(
        elderly_profile={"name": "李阿嬤", "conditions": ["高血壓"]},
        meal_data={
            "total_calories": 520,
            "total_sodium": 380,
            "total_protein": 28,
            "dishes": ["清蒸鱸魚", "清炒青江菜", "半碗糙米飯"],
        },
    )
    print_result("[測試 4] 均衡清淡餐點（高血壓 -> 預期綠燈）", res4, time.time() - t0)
    assert res4["overall_level"] == "green", f"測試 4 應為綠燈，實際為 {res4['overall_level']}"

    # -------------------------------------------------------------------------
    # 測試 5：強制關閉 AI（離線備案模式 + 驗證慢性腎臟病規則）
    # -------------------------------------------------------------------------
    offline_advisor = DietaryAdvisor(use_ai=False)
    assert offline_advisor.genai_client is None, "use_ai=False 時不應建立 genai_client"
    t0 = time.time()
    res5 = offline_advisor.evaluate_meal(
        elderly_profile={"name": "張阿公", "conditions": ["慢性腎臟病"]},
        meal_data={
            "total_calories": 480,
            "total_sodium": 500,
            "total_potassium": 1100,
            "dishes": ["香蕉牛奶", "排骨濃湯", "白飯"],
        },
    )
    print_result("[測試 5] 離線備案模式（use_ai=False + 慢性腎臟病）", res5, time.time() - t0)
    assert res5["overall_level"] == "red", f"離線測試 5 應為紅燈，實際為 {res5['overall_level']}"
    assert "本機規則" in res5["engine_used"], f"use_ai=False 應使用本機規則，實際為 {res5['engine_used']}"

    print("\n" + "=" * 64)
    print("🎉 全部 5 項真實世界與離線備案測試 100% 通過！")
    print("=" * 64)


if __name__ == "__main__":
    main()
