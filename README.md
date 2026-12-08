# MT_Final_Project — CarePlate (Member D)
Personalized Dietary Risk Advisor & Senior-Friendly English Voice Assistant

## 📌 Member D Responsibilities (`D_江鯉庭`)
* **Scope**: Real-time personalized dietary risk evaluation (Red / Yellow / Green traffic-light system), 11 official food allergen checks, BMI-aware & sarcopenia guidance, Adult Daily Recommended Dietary Intake tracking, Two-Track portion balance (Total Calorie Share + Six Food Groups), and natural English voice synthesis (`Edge-TTS`).
* **Tech Stack**: `Python`, `Google Gemini API` (`gemini-3.5-flash-lite`), `Pydantic`, `Rule-Based Clinical Guardrails`, `Edge-TTS`

---

## 📁 Core Files
| File | Description |
| :--- | :--- |
| `dietary_advisor.py` | **Core module (`DietaryAdvisor`)** for Members A / E to import into the main application |
| `requirements.txt` | Required Python packages |
| `.env.example` | Environment variable template (copy to `.env` and add `GEMINI_API_KEY`) |
| `.gitignore` | Excludes `.env`, `__pycache__`, and `.mp3` audio artifacts |

---

## 🚀 Setup
```bash
pip install -r requirements.txt
# Copy .env.example to .env and fill in GEMINI_API_KEY (falls back to offline rules if omitted)
```

---

## 🔗 Integration Guide for Members A / B / C / E
```python
from dietary_advisor import DietaryAdvisor

advisor = DietaryAdvisor(use_ai=True)

result = advisor.evaluate_meal(
    elderly_profile={
        "name": "Grandpa Wang",
        "conditions": ["Hypertension", "Gout"],
        "allergies": [
            "Crustaceans & products (shrimp, crab, lobster)",
            "Peanuts & products",
        ],
        "height_cm": 168,   # optional (for BMI & personalized daily calories)
        "weight_kg": 74,    # optional
    },
    meal_data={
        "total_calories": 720,   # optional (Gemini estimates if omitted)
        "total_sodium": 1250,    # optional
        "total_potassium": 520,  # optional
        "total_sugar": 8.0,      # optional
        "total_protein": 24.0,   # optional
        "dishes": [
            {"name": "Simmered Chicken & Pickled Bamboo Soup", "portion": "1 large bowl"},
            {"name": "Stir-fried Cabbage", "portion": "1 plate"},
        ],
    },
)

audio_path = advisor.generate_voice(result["speech_text"], "advice.mp3")
```

### Key Output Fields (`result`)
* `overall_level`: `"red"` / `"yellow"` / `"green"`
* `overall_status` & `status_color`: Display badge text & hex color
* `bmi`, `bmi_category`, `bmi_advice`: Calculated BMI, category, and personalized advice
* `daily_recommended_intake` & `meal_share_of_daily`: Adult daily standards and `%` used by this meal
* `calorie_balance_status`: Track 1 calorie check (`"too_low"` / `"balanced"` / `"too_high"`)
* `food_group_assessments`: Track 2 Six Food Groups check (`Whole Grains & Tubers`, `Soy, Fish, Eggs & Meat`, `Vegetables`, `Fruits`, `Dairy`, `Oils, Fats & Nuts`) with `estimated_servings`, `recommended_per_meal`, `status` (`"too_little"` / `"balanced"` / `"too_much"`), and `note`
* `dish_assessments`: List of `{"name", "level", "reason"}`
* `alerts` / `cautions` / `praises` & `sarcopenia_note`
* `speech_text`: Natural English script ready for `generate_voice()`
