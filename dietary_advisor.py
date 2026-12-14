"""
CarePlate - Member D Core Module: Personalized Dietary Risk Advisor & Senior-Friendly TTS
File: dietary_advisor.py

Core Architecture (Hybrid Real-Time AI + Clinical Guardrails + Offline Fallback):
1. [Primary Engine - Gemini API Real-Time Structured Clinical Reasoning]:
   - Evaluates any real-world dishes and portions (either full nutrition dicts from Members B/C
     or plain dish names with optional portions).
   - Uses Pydantic Structured Output to return standardized JSON: per-dish traffic-light levels,
     calorie/sodium estimation when omitted, BMI-aware & sarcopenia guidance, adult daily intake
     context, and a warm, natural conversational English pre-meal voice script.
2. [Clinical Safety Guardrails + Offline Rule Engine]:
   - Enforces deterministic numeric safety thresholds (sodium, potassium, sugar, calories, protein,
     purines) so critical red-light alerts are never missed or downgraded.
   - Incorporates Height/Weight/BMI calculations and Adult Daily Recommended Dietary Intake standards.
   - Falls back seamlessly to the local rule-based engine when offline or when AI is disabled.
3. [Senior-Friendly Voice Synthesis (Edge-TTS)]:
   - Uses natural English neural voices (default: `en-US-AvaMultilingualNeural`) with adjustable
     speech rate and optional ffmpeg mid-low frequency EQ boost (500Hz-1500Hz).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
from typing import Any, Literal, Optional

import edge_tts
from dotenv import load_dotenv
from pydantic import BaseModel, Field

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_MODULE_DIR, ".env"))
load_dotenv()


# =============================================================================
# Gemini Structured Output JSON Schema
# =============================================================================
class DishAssessment(BaseModel):
    name: str = Field(description="Dish name")
    level: Literal["red", "yellow", "green"] = Field(
        description="Per-dish traffic light: red=acute risk/avoid, yellow=limit portion or eat veggies first, green=safe and healthy"
    )
    reason: str = Field(description="Concise explanation for the user/caregiver (10-25 words in English)")


class FoodGroupAssessment(BaseModel):
    group: Literal[
        "Whole Grains & Tubers",
        "Soy, Fish, Eggs & Meat",
        "Vegetables",
        "Fruits",
        "Dairy",
        "Oils, Fats & Nuts",
    ] = Field(description="One of the 6 standard food groups")
    estimated_servings: float = Field(description="Estimated servings in this meal (0.0 if absent)")
    status: Literal["too_little", "balanced", "too_much"] = Field(
        description="Whether this food group in the current meal is too_little, balanced, or too_much"
    )
    note: str = Field(description="Short practical note on portion adequacy (8-18 words in English)")


class MealEvaluationSchema(BaseModel):
    overall_level: Literal["red", "yellow", "green"] = Field(
        description="Overall meal status: MUST be 'red' if any acute contraindication or red dish exists"
    )
    estimated_calories: int = Field(
        description="Estimated total meal calories (kcal). Keep provided value if given, otherwise estimate from dishes & portions"
    )
    estimated_sodium: int = Field(
        description="Estimated total meal sodium (mg). Keep provided value if given, otherwise estimate from dishes & portions"
    )
    estimated_protein_g: float = Field(
        description="Estimated total meal protein (g). Keep provided value if given, otherwise estimate from dishes & portions"
    )
    estimated_sugar_g: float = Field(
        description="Estimated total meal sugar (g). Keep provided value if given, otherwise estimate from dishes & portions"
    )
    estimated_potassium_mg: int = Field(
        description="Estimated total meal potassium (mg). Keep provided value if given, otherwise estimate from dishes & portions"
    )
    dish_assessments: list[DishAssessment] = Field(
        description="Per-dish red/yellow/green assessment"
    )
    non_food_items: list[str] = Field(
        default_factory=list,
        description="List any dish names that are NOT real edible food or beverages (e.g., people's names like '阿姆斯特朗', objects, gibberish). Empty list if all items are real food."
    )
    food_group_assessments: list[FoodGroupAssessment] = Field(
        description="Assessment for ALL 6 food groups (Whole Grains & Tubers, Soy/Fish/Eggs/Meat, Vegetables, Fruits, Dairy, Oils/Fats/Nuts)"
    )
    alerts: list[str] = Field(
        description="Red-light acute risk warnings based on medical conditions/allergies; empty list if none"
    )
    cautions: list[str] = Field(
        description="Yellow-light reminders (portion control, eating order, BMI-based calorie/sugar/fat cautions); empty list if none"
    )
    praises: list[str] = Field(
        description="Green-light positive encouragement for healthy items or balanced nutrition; empty list if none"
    )
    bmi_advice: str = Field(
        description="Short personalized dietary note tailored to the user's BMI category and muscle/weight maintenance (15-30 words in English)"
    )
    sarcopenia_note: str = Field(
        description="Short note on calorie and protein sufficiency to prevent muscle loss / sarcopenia (15-30 words in English)"
    )
    speech_text: str = Field(
        description="55-95 words of warm, natural, everyday spoken English pre-meal advice suitable for TTS. No markdown, bullets, or emojis."
    )


class DietaryAdvisor:
    """
    Personalized Dietary Risk Engine (Gemini Real-Time Reasoning + Clinical Guardrails + BMI & Daily Standards + Edge-TTS)
    """

    # Per-meal clinical reference thresholds (local guardrails & fallback)
    SODIUM_LIMIT_NORMAL = 800          # General adult per-meal sodium cap (mg)
    SODIUM_LIMIT_HYPERTENSION = 600    # Hypertension / CKD per-meal sodium alert threshold (mg)
    POTASSIUM_LIMIT_CKD = 800          # CKD per-meal potassium alert threshold (mg)
    SUGAR_LIMIT_DIABETES = 25          # Diabetes per-meal added sugar alert threshold (g)
    PROTEIN_MIN_SARCOPENIA = 15        # General older adult minimum protein per meal (g)
    CALORIE_MIN_SUGGESTED = 350        # Suggested minimum meal calories (kcal)
    CALORIE_MAX_SUGGESTED = 800        # Suggested maximum meal calories (kcal)

    # Adult Daily Recommended Dietary Intake Standards (WHO / USDA / Dietary Guidelines)
    ADULT_DAILY_STANDARDS = {
        "calories_kcal": 2000,         # Standard adult reference (personalized if height/weight given)
        "protein_g": 56,               # ~0.8-1.0 g/kg/day general adult (seniors: 1.0-1.2 g/kg unless CKD)
        "sodium_mg_general": 2300,     # General adult upper limit (WHO recommends < 2000 mg)
        "sodium_mg_hypertension": 1500,# Stricter limit for hypertension / CKD
        "potassium_mg_general": 3000,  # General adult target (~2600-3400 mg/day)
        "potassium_mg_ckd": 2000,      # Restricted limit for CKD
        "added_sugar_g_max": 25,       # WHO conditional target (< 25 g/day; general cap < 50 g)
        "fiber_g": 28,                 # Adult daily dietary fiber target (25-30 g/day)
        "water_ml": 1800,              # Typical daily fluid target (1500-2000 mL unless CKD fluid-restricted)
    }

    # Taiwan FDA 11 Official Food Allergen Categories (with regulatory exemptions)
    OFFICIAL_11_ALLERGENS = {
        "crustaceans": {
            "label": "Crustaceans & products (shrimp, crab, lobster)",
            "keywords": ("shrimp", "prawn", "crab", "lobster", "crawfish", "crustacean", "krill", "蝦", "蟹", "龍蝦", "甲殼"),
        },
        "mango": {
            "label": "Mango & products",
            "keywords": ("mango", "芒果"),
        },
        "peanuts": {
            "label": "Peanuts & products",
            "keywords": ("peanut", "groundnut", "花生"),
        },
        "milk": {
            "label": "Milk / goat's milk & products (excl. lactitol)",
            "keywords": ("milk", "cheese", "butter", "cream", "yogurt", "whey", "casein", "goat milk", "latte", "milk tea", "奶", "乳酪", "起司", "奶油", "優格"),
            "exemptions": ("lactitol", "乳糖醇"),
        },
        "eggs": {
            "label": "Eggs & products",
            "keywords": ("egg", "mayonnaise", "omelet", "custard", "蛋", "美乃滋", "布丁"),
        },
        "tree_nuts": {
            "label": "Tree nuts & products (almond, walnut, cashew, etc.)",
            "keywords": ("almond", "walnut", "cashew", "hazelnut", "pistachio", "pecan", "macadamia", "pine nut", "chestnut", "nut", "堅果", "杏仁", "核桃", "腰果", "開心果", "夏威夷豆"),
        },
        "sesame": {
            "label": "Sesame & products",
            "keywords": ("sesame", "tahini", "芝麻", "麻油", "胡麻"),
        },
        "gluten": {
            "label": "Gluten-containing grains & products (excl. glucose syrup, maltodextrin, alcohol)",
            "keywords": ("wheat", "barley", "rye", "oat", "gluten", "bread", "toast", "noodle", "pasta", "vermicelli", "dumpling", "bun", "flour", "cake", "pastry", "麵", "麵包", "吐司", "麥", "麩質", "水餃", "饅頭", "蛋糕"),
            "exemptions": ("glucose syrup", "maltodextrin", "wine", "alcohol", "葡萄糖漿", "麥芽糊精", "酒"),
        },
        "soybeans": {
            "label": "Soybeans & products (excl. refined soy oil, tocopherols, phytosterols)",
            "keywords": ("soy", "soya", "tofu", "edamame", "miso", "tempeh", "soy sauce", "豆漿", "豆腐", "豆干", "毛豆", "味噌", "醬油", "大豆", "黃豆"),
            "exemptions": ("refined soybean oil", "tocopherol", "phytosterol", "精煉大豆油", "生育醇", "植物固醇"),
        },
        "fish": {
            "label": "Fish & products (excl. fish gelatin for vitamin/wine use)",
            "keywords": ("fish", "salmon", "tuna", "cod", "sea bass", "mackerel", "sardine", "anchovy", "fish sauce", "bonito", "魚", "鱸魚", "鮭魚", "鮪魚", "鱈魚", "吻仔魚", "柴魚"),
            "exemptions": ("fish gelatin", "魚明膠"),
        },
        "sulfites": {
            "label": "Sulfites (>= 10 mg/kg SO2 residue: dried fruits, wine, pickled/bleached items)",
            "keywords": ("sulfite", "sulphite", "sulfur dioxide", "dried fruit", "raisin", "wine", "pickled", "bleached", "bamboo", "亞硫酸鹽", "二氧化硫", "果乾", "葡萄乾", "葡萄酒", "醃漬", "筍乾", "金針"),
        },
    }

    # Standard 6 Food Groups: per-meal & daily recommended serving ranges
    SIX_FOOD_GROUPS = {
        "Whole Grains & Tubers": {"daily": "6-12 servings", "per_meal": "1.5-4.0 servings", "min_meal": 1.5, "max_meal": 4.0, "unit": "svg"},
        "Soy, Fish, Eggs & Meat": {"daily": "3-8 servings", "per_meal": "1.5-3.0 servings", "min_meal": 1.5, "max_meal": 3.0, "unit": "svg"},
        "Vegetables": {"daily": "3-5 servings", "per_meal": "1.0-2.5 servings", "min_meal": 1.0, "max_meal": 2.5, "unit": "svg"},
        "Fruits": {"daily": "2-4 servings", "per_meal": "0-1.5 servings", "min_meal": 0.0, "max_meal": 1.5, "unit": "svg"},
        "Dairy": {"daily": "1.5-2 cups", "per_meal": "0-1.0 cup", "min_meal": 0.0, "max_meal": 1.0, "unit": "cup"},
        "Oils, Fats & Nuts": {"daily": "3-7 tsp + 1 nut svg", "per_meal": "1.0-2.5 servings", "min_meal": 1.0, "max_meal": 2.5, "unit": "svg"},
    }

    DEFAULT_MODELS = [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.8-flash",
    ]

    STATUS_MAP = {
        "red": ("🔴 Red Light (Acute Risk - Avoid)", "#E53E3E"),
        "yellow": ("🟡 Yellow Light (Caution - Adjust Balance)", "#DD6B20"),
        "green": ("🟢 Green Light (Safe & Balanced)", "#38A169"),
    }

    def __init__(
        self,
        api_key: Optional[str] = None,
        use_ai: bool = True,
        voice: str = "en-US-AvaMultilingualNeural",
        speech_rate: str = "-5%",
        speech_pitch: str = "+0Hz",
        speech_volume: str = "+0%",
        model_candidates: Optional[list[str]] = None,
    ):
        """
        Initialize DietaryAdvisor.

        :param api_key: Google Gemini API Key (auto-reads GEMINI_API_KEY env var if omitted and use_ai=True)
        :param use_ai: Enable Gemini API real-time evaluation (False forces local offline rule engine)
        :param voice: Edge-TTS voice, default 'en-US-AvaMultilingualNeural' (natural conversational English)
        :param speech_rate: Speech rate adjustment, default '-5%' (clear & comfortable; use '-15%' for 0.85x slow mode)
        :param speech_pitch: Pitch adjustment, default '+0Hz' (natural voice without distortion)
        :param speech_volume: Volume adjustment, default '+0%'
        :param model_candidates: Optional list of Gemini model fallbacks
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
                from google.genai import types
                self.genai_client = genai.Client(
                    api_key=self.api_key,
                    http_options=types.HttpOptions(timeout=30_000),
                )
            except Exception as e:
                print(f"[Warning] Failed to initialize Gemini Client, falling back to local rules: {e}")

    # =========================================================================
    # Input Normalization & BMI / Daily Standard Helpers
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
        return any(any(kw in cond.lower() for kw in keywords) for cond in conditions)

    @staticmethod
    def _to_number(val: Any) -> Optional[float]:
        if val is None or val == "":
            return None
        try:
            num = float(val)
            return num if num >= 0 else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def calculate_bmi(height_cm: Optional[float], weight_kg: Optional[float]) -> tuple[Optional[float], Optional[str]]:
        """Calculate BMI and standard adult category from height (cm) and weight (kg)."""
        if not height_cm or not weight_kg or height_cm <= 0 or weight_kg <= 0:
            return None, None
        height_m = height_cm / 100.0
        bmi = round(weight_kg / (height_m ** 2), 1)
        if bmi < 18.5:
            category = "Underweight"
        elif bmi < 25.0:
            category = "Normal Weight"
        elif bmi < 30.0:
            category = "Overweight"
        else:
            category = "Obese"
        return bmi, category

    def build_daily_recommended_intake(
        self,
        conditions: list[str],
        height_cm: Optional[float],
        weight_kg: Optional[float],
        bmi: Optional[float],
        bmi_category: Optional[str],
    ) -> dict[str, Any]:
        """
        Build personalized Adult Daily Recommended Dietary Intake standards
        combining general adult DRI/WHO baselines, BMI, and chronic conditions.
        """
        has_htn = self._has_condition(conditions, ("hypertension", "high blood pressure", "blood pressure", "高血壓", "血壓"))
        has_ckd = self._has_condition(conditions, ("kidney", "ckd", "renal", "腎臟", "腎病", "洗腎"))
        has_dm = self._has_condition(conditions, ("diabetes", "diabetic", "blood sugar", "糖尿", "血糖"))

        # Personalized daily calorie target (~25-30 kcal/kg for normal/senior, adjusted for BMI)
        if weight_kg and weight_kg > 0:
            if bmi_category == "Underweight":
                cal_target = int(round(weight_kg * 32 / 50) * 50)
            elif bmi_category in ("Overweight", "Obese"):
                cal_target = int(round(weight_kg * 23 / 50) * 50)
            else:
                cal_target = int(round(weight_kg * 28 / 50) * 50)
            cal_target = max(1400, min(2600, cal_target))
            protein_target = round(weight_kg * (0.7 if has_ckd else 1.0), 1)
        else:
            cal_target = self.ADULT_DAILY_STANDARDS["calories_kcal"]
            protein_target = 45.0 if has_ckd else float(self.ADULT_DAILY_STANDARDS["protein_g"])

        sodium_limit = (
            self.ADULT_DAILY_STANDARDS["sodium_mg_hypertension"]
            if (has_htn or has_ckd)
            else self.ADULT_DAILY_STANDARDS["sodium_mg_general"]
        )
        potassium_limit = (
            self.ADULT_DAILY_STANDARDS["potassium_mg_ckd"]
            if has_ckd
            else self.ADULT_DAILY_STANDARDS["potassium_mg_general"]
        )
        sugar_limit = 20 if has_dm else self.ADULT_DAILY_STANDARDS["added_sugar_g_max"]

        return {
            "daily_calories_kcal": cal_target,
            "daily_protein_g": protein_target,
            "daily_sodium_limit_mg": sodium_limit,
            "daily_potassium_mg": potassium_limit,
            "daily_potassium_is_upper_limit": has_ckd,
            "daily_added_sugar_limit_g": sugar_limit,
            "daily_fiber_g": self.ADULT_DAILY_STANDARDS["fiber_g"],
            "daily_water_ml": self.ADULT_DAILY_STANDARDS["water_ml"],
            "adult_baseline_calories_kcal": self.ADULT_DAILY_STANDARDS["calories_kcal"],
            "adult_baseline_sodium_mg": self.ADULT_DAILY_STANDARDS["sodium_mg_general"],
            "bmi": bmi,
            "bmi_category": bmi_category,
            "height_cm": height_cm,
            "weight_kg": weight_kg,
        }

    @staticmethod
    def _default_bmi_advice(bmi: Optional[float], bmi_category: Optional[str]) -> str:
        if bmi is None or bmi_category is None:
            return "Add height and weight to unlock personalized BMI calorie and protein guidance."
        if bmi_category == "Underweight":
            return f"BMI {bmi} (Underweight): prioritize nutrient-dense meals and quality protein to rebuild strength and prevent muscle loss."
        if bmi_category == "Normal Weight":
            return f"BMI {bmi} (Normal Weight): maintain balanced portions with steady protein and vegetables to protect muscle mass."
        if bmi_category == "Overweight":
            return f"BMI {bmi} (Overweight): moderate refined carbs and fried foods while keeping lean protein adequate."
        return f"BMI {bmi} (Obese): reduce excess calories, sugary drinks, and saturated fats while keeping high-fiber veggies and lean protein."

    # =========================================================================
    # Main Entry Point: evaluate_meal
    # =========================================================================
    def evaluate_meal(self, elderly_profile: dict, meal_data: dict) -> dict:
        """
        Evaluate a meal for personalized dietary risks, BMI guidance, daily intake share,
        and generate a conversational English voice script.

        :param elderly_profile:
            {
                "name": "Grandpa Wang",
                "conditions": ["Hypertension", "Gout"],
                "height_cm": 165,        # optional
                "weight_kg": 62,         # optional
                "notes": "optional notes"
            }
        :param meal_data:
            {
                "dishes": [{"name": "Braised Pork Rice", "portion": "1 bowl"}, ...],
                "total_calories": 720,   # optional; Gemini estimates if omitted
                "total_sodium": 1250,    # optional
                "total_potassium": 520,  # optional
                "total_sugar": 8.0,      # optional
                "total_protein": 24.0    # optional
            }
        """
        name = str(elderly_profile.get("name") or "Friend").strip()
        conditions = self._normalize_conditions(elderly_profile.get("conditions", []))
        allergies = self._normalize_conditions(elderly_profile.get("allergies", []))
        profile_notes = str(elderly_profile.get("notes") or "").strip()

        height_cm = self._to_number(elderly_profile.get("height_cm"))
        weight_kg = self._to_number(elderly_profile.get("weight_kg"))

        # Compatibility with Member A's page.py (which may pack height/weight/allergies into `notes`)
        if height_cm is None and profile_notes:
            m_h = re.search(r"身高[：:]\s*([0-9]+(?:\.[0-9]+)?)\s*cm", profile_notes, re.IGNORECASE)
            if m_h:
                height_cm = self._to_number(m_h.group(1))
        if weight_kg is None and profile_notes:
            m_w = re.search(r"體重[：:]\s*([0-9]+(?:\.[0-9]+)?)\s*kg", profile_notes, re.IGNORECASE)
            if m_w:
                weight_kg = self._to_number(m_w.group(1))
        if not allergies and profile_notes:
            m_a = re.search(r"過敏原[：:]\s*([^。\n]+)", profile_notes)
            if m_a and "無已知" not in m_a.group(1):
                allergies = self._normalize_conditions(m_a.group(1))

        bmi, bmi_category = self.calculate_bmi(height_cm, weight_kg)
        daily_standards = self.build_daily_recommended_intake(conditions, height_cm, weight_kg, bmi, bmi_category)

        dishes = self._normalize_dishes(meal_data.get("dishes", []))
        if not dishes:
            return {
                "overall_level": "yellow",
                "overall_status": "🟡 Yellow Light (No Dishes Detected)",
                "status_color": "#DD6B20",
                "total_calories": None,
                "total_sodium": None,
                "total_potassium": None,
                "total_sugar": None,
                "total_protein": None,
                "is_nutrition_estimated": False,
                "errors": ["No dishes were detected or entered."],
                "bmi": bmi,
                "bmi_category": bmi_category,
                "bmi_advice": self._default_bmi_advice(bmi, bmi_category),
                "daily_recommended_intake": daily_standards,
                "meal_share_of_daily": {"calories_pct": 0.0, "sodium_pct": 0.0},
                "calorie_balance_status": "too_low",
                "food_group_assessments": [],
                "dish_assessments": [],
                "alerts": [],
                "cautions": ["No dishes were detected or entered. Please take a clear photo of your meal or enter dish names."],
                "praises": [],
                "sarcopenia_note": "Remember to eat regular meals with adequate protein to maintain muscle strength.",
                "speech_text": f"Hi {name}, I do not see any dishes on the plate yet. Please take another clear photo of your meal before eating.",
                "engine_used": "Input Check (No Dishes Provided)",
            }

        total_calories = self._to_number(meal_data.get("total_calories"))
        total_sodium = self._to_number(meal_data.get("total_sodium"))
        total_potassium = self._to_number(meal_data.get("total_potassium"))
        total_sugar = self._to_number(meal_data.get("total_sugar"))
        total_protein = self._to_number(meal_data.get("total_protein"))

        if total_sodium is None:
            dish_sodiums = [self._to_number(d.get("sodium")) for d in dishes]
            valid_sodiums = [s for s in dish_sodiums if s is not None]
            if valid_sodiums:
                total_sodium = sum(valid_sodiums)

        # ---------------------------------------------------------------------
        # Track 1: Gemini Real-Time Structured Clinical Evaluation
        # ---------------------------------------------------------------------
        ai_result: Optional[MealEvaluationSchema] = None
        used_model: Optional[str] = None
        ai_error: Optional[str] = None

        if self.use_ai and self.genai_client:
            try:
                ai_result, used_model = self._evaluate_with_gemini(
                    name=name,
                    conditions=conditions,
                    allergies=allergies,
                    profile_notes=profile_notes,
                    dishes=dishes,
                    total_calories=total_calories,
                    total_sodium=total_sodium,
                    total_potassium=total_potassium,
                    total_sugar=total_sugar,
                    total_protein=total_protein,
                    daily_standards=daily_standards,
                )
            except Exception as e:
                ai_error = str(e)
                print(f"[Info] Gemini real-time evaluation failed, switching to local rule engine: {e}")

        if ai_result is not None:
            is_estimated = (
                (total_calories is None)
                or (total_sodium is None)
                or (total_protein is None)
                or (total_sugar is None)
                or (total_potassium is None)
            )
            final_calories = int(round(total_calories)) if total_calories is not None else ai_result.estimated_calories
            final_sodium = int(round(total_sodium)) if total_sodium is not None else ai_result.estimated_sodium
            final_protein = round(total_protein, 1) if total_protein is not None else round(float(ai_result.estimated_protein_g), 1)
            final_sugar = round(total_sugar, 1) if total_sugar is not None else round(float(ai_result.estimated_sugar_g), 1)
            final_potassium = int(round(total_potassium)) if total_potassium is not None else int(round(ai_result.estimated_potassium_mg))

            display_by_name = {
                str(d.get("name", "")).strip(): str(d.get("display_name") or d.get("name", "")).strip()
                for d in dishes
                if d.get("name")
            }
            alerts = [a.strip() for a in ai_result.alerts if a.strip()]
            cautions = [c.strip() for c in ai_result.cautions if c.strip()]
            praises = [p.strip() for p in ai_result.praises if p.strip()]
            dish_assessments = []
            for d in ai_result.dish_assessments:
                dd = d.model_dump()
                raw_n = str(dd.get("name", "")).strip()
                if raw_n in display_by_name:
                    dd["name"] = display_by_name[raw_n]
                dish_assessments.append(dd)
            bmi_advice = ai_result.bmi_advice.strip() or self._default_bmi_advice(bmi, bmi_category)
            sarcopenia_note = ai_result.sarcopenia_note.strip()
            speech_text = self._clean_speech_text(ai_result.speech_text)

            # Track 2: Deterministic Clinical Guardrails
            guard_alerts, guard_cautions = self._apply_clinical_guardrails(
                conditions=conditions,
                allergies=allergies,
                dishes=dishes,
                total_calories=total_calories,
                total_sodium=total_sodium,
                total_potassium=total_potassium,
                total_sugar=total_sugar,
                total_protein=total_protein,
                bmi_category=bmi_category,
                existing_alerts=alerts,
                existing_cautions=cautions,
            )
            alerts.extend(guard_alerts)
            cautions.extend(guard_cautions)

            level = ai_result.overall_level
            if alerts or any(d["level"] == "red" for d in dish_assessments):
                level = "red"
            elif level == "green" and (cautions or any(d["level"] == "yellow" for d in dish_assessments)):
                level = "yellow"

            overall_status, status_color = self.STATUS_MAP[level]
            meal_share = self._compute_daily_share(final_calories, final_sodium, final_protein, daily_standards)
            cal_status = self._classify_calorie_balance(final_calories, daily_standards["daily_calories_kcal"])
            food_groups = self._enrich_food_groups([fg.model_dump() for fg in ai_result.food_group_assessments])

            return {
                "overall_level": level,
                "overall_status": overall_status,
                "status_color": status_color,
                "total_calories": final_calories,
                "total_sodium": final_sodium,
                "total_potassium": final_potassium,
                "total_sugar": final_sugar,
                "total_protein": final_protein,
                "is_nutrition_estimated": is_estimated,
                "is_partial_nutrition": False,
                "errors": [],
                "bmi": bmi,
                "bmi_category": bmi_category,
                "bmi_advice": bmi_advice,
                "daily_recommended_intake": daily_standards,
                "meal_share_of_daily": meal_share,
                "calorie_balance_status": cal_status,
                "food_group_assessments": food_groups,
                "dish_assessments": dish_assessments,
                "non_food_items": [x.strip() for x in getattr(ai_result, "non_food_items", []) if x and x.strip()],
                "alerts": alerts,
                "cautions": cautions,
                "praises": praises,
                "sarcopenia_note": sarcopenia_note,
                "speech_text": speech_text,
                "engine_used": f"Gemini Real-Time ({used_model}) + Clinical Guardrails",
            }

        # ---------------------------------------------------------------------
        # Offline Fallback: Local Rule-Based Engine
        # ---------------------------------------------------------------------
        partial_totals = None
        detail = meal_data.get("detail") if isinstance(meal_data, dict) else None
        if isinstance(detail, dict) and any(d.get("matched") for d in detail.get("dishes", [])):
            partial_totals = detail.get("total")
        not_found_list = list(meal_data.get("not_found") or []) if isinstance(meal_data, dict) else []

        return self._evaluate_local_fallback(
            name=name,
            conditions=conditions,
            allergies=allergies,
            dishes=dishes,
            total_calories=total_calories,
            total_sodium=total_sodium,
            total_potassium=total_potassium,
            total_sugar=total_sugar,
            total_protein=total_protein,
            daily_standards=daily_standards,
            fallback_reason=ai_error,
            partial_totals=partial_totals,
            not_found_items=not_found_list,
        )

    @staticmethod
    def _compute_daily_share(
        calories: Optional[int],
        sodium: Optional[int],
        protein: Optional[float],
        daily_standards: dict[str, Any],
    ) -> dict[str, Optional[float]]:
        cal_pct = (
            round((calories / daily_standards["daily_calories_kcal"]) * 100, 1)
            if (calories is not None and daily_standards["daily_calories_kcal"])
            else None
        )
        sod_pct = (
            round((sodium / daily_standards["daily_sodium_limit_mg"]) * 100, 1)
            if (sodium is not None and daily_standards["daily_sodium_limit_mg"])
            else None
        )
        pro_pct = (
            round((protein / daily_standards["daily_protein_g"]) * 100, 1)
            if (protein is not None and daily_standards["daily_protein_g"])
            else None
        )
        return {
            "calories_pct": cal_pct,
            "sodium_pct": sod_pct,
            "protein_pct": pro_pct,
        }

    @staticmethod
    def _classify_calorie_balance(meal_calories: Optional[int], daily_calories: int) -> str:
        """Track 1: Classify single-meal calorie share vs. daily budget (ideal single meal ~20%-45%)."""
        if meal_calories is None or daily_calories <= 0:
            return "unknown"
        pct = (meal_calories / daily_calories) * 100
        if pct < 18.0:
            return "too_low"
        if pct > 45.0:
            return "too_high"
        return "balanced"

    def _enrich_food_groups(self, raw_groups: list[dict]) -> list[dict]:
        """Ensure all 6 food groups are present and status strictly matches min_meal/max_meal."""
        by_name = {g["group"]: g for g in raw_groups if g.get("group") in self.SIX_FOOD_GROUPS}
        enriched: list[dict] = []
        for group_name, spec in self.SIX_FOOD_GROUPS.items():
            item = by_name.get(group_name)
            est = round(float(item.get("estimated_servings", 0.0)), 1) if item else 0.0
            if est < spec["min_meal"]:
                status = "too_little"
            elif est > spec["max_meal"]:
                status = "too_much"
            else:
                status = "balanced"

            raw_status = item.get("status") if item else None
            raw_note = str(item.get("note", "")).strip() if item else ""
            if raw_note and raw_status == status:
                note = raw_note
            elif status == "too_little":
                note = f"Below per-meal target ({spec['per_meal']}); add more in this or next meal."
            elif status == "too_much":
                note = f"Exceeds per-meal target ({spec['per_meal']}); consider trimming the portion."
            elif est == 0.0:
                note = "Optional per meal; include elsewhere today for full daily variety."
            else:
                note = f"Within reasonable per-meal range ({spec['per_meal']})."

            enriched.append({
                "group": group_name,
                "estimated_servings": est,
                "unit": spec["unit"],
                "recommended_per_meal": spec["per_meal"],
                "recommended_daily": spec["daily"],
                "status": status,
                "note": note,
            })
        return enriched

    def _estimate_food_groups_offline(self, dishes: list[dict]) -> list[dict]:
        """Track 2 Offline Fallback: Classify dishes into the 6 food groups and check portion adequacy."""
        counts = {g: 0.0 for g in self.SIX_FOOD_GROUPS}
        kw_map = {
            "Whole Grains & Tubers": ("rice", "brown rice", "noodle", "vermicelli", "bread", "toast", "congee", "porridge", "sweet potato", "corn", "bento", "飯", "麵", "粥", "吐司", "地瓜", "饅頭"),
            "Soy, Fish, Eggs & Meat": ("chicken", "pork", "beef", "fish", "sea bass", "shrimp", "egg", "tofu", "soy", "edamame", "meat", "duck", "bento", "雞", "豬", "牛", "魚", "蝦", "蛋", "豆腐", "豆干", "肉"),
            "Vegetables": ("cabbage", "broccoli", "bok choy", "spinach", "greens", "vegetable", "bitter melon", "seaweed", "leaves", "菜", "花椰菜", "菠菜", "地瓜葉", "苦瓜", "紫菜"),
            "Fruits": ("banana", "apple", "mango", "starfruit", "kiwi", "fruit", "smoothie", "juice", "香蕉", "蘋果", "芒果", "楊桃", "水果"),
            "Dairy": ("milk", "cheese", "yogurt", "latte", "milk tea", "奶", "起司", "優格"),
            "Oils, Fats & Nuts": ("fried", "deep-fried", "stir-fried", "braised", "fatty", "pork belly", "oil", "peanut", "walnut", "sesame", "nut", "炸", "炒", "滷", "控肉", "油", "花生", "堅果", "芝麻"),
        }
        for d in dishes:
            text = (d["name"] + " " + " ".join(str(a) for a in d.get("attributes", []))).lower()
            portion = str(d.get("portion", "")).lower()
            mult = 0.5 if ("half" in portion or "半" in portion) else (2.0 if ("large" in portion or "2 " in portion or "大" in portion) else 1.0)
            for group_name, kws in kw_map.items():
                if any(k in text for k in kws):
                    counts[group_name] += 1.5 * mult if group_name in ("Whole Grains & Tubers", "Soy, Fish, Eggs & Meat") else 1.0 * mult

        raw = []
        for group_name, spec in self.SIX_FOOD_GROUPS.items():
            val = round(counts[group_name], 1)
            if val < spec["min_meal"]:
                status = "too_little"
                note = f"Below per-meal target ({spec['per_meal']}); add more in this or next meal."
            elif val > spec["max_meal"]:
                status = "too_much"
                note = f"Exceeds per-meal target ({spec['per_meal']}); consider trimming portion."
            else:
                status = "balanced"
                note = f"Within reasonable per-meal range ({spec['per_meal']})."
            raw.append({
                "group": group_name,
                "estimated_servings": val,
                "status": status,
                "note": note,
            })
        return self._enrich_food_groups(raw)

    # =========================================================================
    # Gemini Real-Time Structured Evaluation
    # =========================================================================
    def _evaluate_with_gemini(
        self,
        name: str,
        conditions: list[str],
        allergies: list[str],
        profile_notes: str,
        dishes: list[dict],
        total_calories: Optional[float],
        total_sodium: Optional[float],
        total_potassium: Optional[float],
        total_sugar: Optional[float],
        total_protein: Optional[float],
        daily_standards: dict[str, Any],
    ) -> tuple[MealEvaluationSchema, str]:
        from google.genai import types

        cond_str = ", ".join(conditions) if conditions else "No specific chronic disease (general senior wellness & sarcopenia prevention)"
        allergy_str = ", ".join(allergies) if allergies else "None reported"

        bmi_str = (
            f"{daily_standards['bmi']} ({daily_standards['bmi_category']}, "
            f"Height: {daily_standards['height_cm']} cm, Weight: {daily_standards['weight_kg']} kg)"
            if daily_standards["bmi"] is not None
            else "Not provided"
        )

        nutrition_lines = []
        if total_calories is not None:
            nutrition_lines.append(f"- Known total calories: {int(round(total_calories))} kcal")
        else:
            nutrition_lines.append("- Total calories: not provided (estimate realistically based on dishes & portions)")
        if total_sodium is not None:
            nutrition_lines.append(f"- Known total sodium: {int(round(total_sodium))} mg")
        else:
            nutrition_lines.append("- Total sodium: not provided (estimate realistically based on dishes, sauces & portions)")
        if total_potassium is not None:
            nutrition_lines.append(f"- Known total potassium: {int(round(total_potassium))} mg")
        if total_sugar is not None:
            nutrition_lines.append(f"- Known added sugar: {total_sugar} g")
        if total_protein is not None:
            nutrition_lines.append(f"- Known protein: {total_protein} g")

        dishes_json = json.dumps(dishes, ensure_ascii=False)

        prompt = f"""You are a senior clinical dietitian and elder-care specialist for the CarePlate smart dietary safety system.
Evaluate the user's upcoming meal flexibly and accurately in **English** based on real ingredients, cooking methods, sauces/broth, and **portion sizes** (never rely only on tags).

[User Profile]
- Name: {name}
- Chronic Conditions: {cond_str}
- Food Allergens (Taiwan FDA 11-Allergen Standard): {allergy_str}
- Height / Weight / BMI: {bmi_str}
- Care Notes: {profile_notes or "None"}

[Adult Daily Recommended Intake Reference for This User]
- Daily Calorie Target: {daily_standards['daily_calories_kcal']} kcal (general adult baseline: {daily_standards['adult_baseline_calories_kcal']} kcal)
- Daily Protein Target: {daily_standards['daily_protein_g']} g
- Daily Sodium Limit: < {daily_standards['daily_sodium_limit_mg']} mg (general adult baseline: < {daily_standards['adult_baseline_sodium_mg']} mg)
- Daily Potassium Reference: {daily_standards['daily_potassium_mg']} mg ({'upper limit for CKD' if daily_standards['daily_potassium_is_upper_limit'] else 'general target'})
- Daily Added Sugar Limit: < {daily_standards['daily_added_sugar_limit_g']} g
- Daily Fiber Target: {daily_standards['daily_fiber_g']} g

[Meal Dishes & Portions]
{dishes_json}

[Provided Meal Nutrition]
{chr(10).join(nutrition_lines)}

[Clinical & Food Group Rules]
0. **Language, Food Validity & Evidence-Based Accuracy (CRITICAL)**:
   - **Non-Food Detection**: If ANY item in `[Meal Dishes & Portions]` is NOT a real edible food or beverage (for example a person's name like "阿姆斯特朗", an object like "table", or random gibberish), list that item verbatim in `non_food_items`. If all items are real food, return an empty list `[]`.
   - Write ALL fields (`dish_assessments[].name`, `reason`, `alerts`, `cautions`, `praises`, `bmi_advice`, `sarcopenia_note`, `speech_text`) **strictly in English** (never output Chinese or Simplified Chinese; for `dish_assessments[].name`, ALWAYS use `display_name` if provided or an English translation).
   - **Do NOT hallucinate hidden salt/oil on plain ingredients**: Plain/unseasoned ingredients (e.g., plain `Chicken`, `Chicken breast`, `Steamed fish`, `White rice`) are NOT high-sodium unless the cooking method (`braised`, `滷`, `fried`, `炸`, `pickled`, `salted`, `soup/broth`) or provided `sodium > 400 mg` actually shows high sodium.
   - **Track 1 — Total Calorie Budget vs. Daily Target**:
   - Scale calories and sodium according to `portion` / `grams`. Compare meal calories to `{daily_standards['daily_calories_kcal']} kcal/day` (a balanced single meal is typically ~20%-40% of daily calories).
   - **Track 2 — Six Food Groups Adequacy (`food_group_assessments`)**:
     Classify all dishes/ingredients into the 6 standard food groups and estimate servings in this meal (`0.0` if absent), marking each group as `too_little`, `balanced`, or `too_much` against reasonable per-meal ranges:
     1) `Whole Grains & Tubers` (per meal: 1.5-4.0 servings; 1 bowl rice = ~4 servings, half bowl = 2 servings)
     2) `Soy, Fish, Eggs & Meat` (per meal: 1.5-3.0 servings; 1 egg or half box tofu or ~35g meat/fish = 1 serving)
     3) `Vegetables` (per meal: 1.0-2.5 servings; 1 plate ~ 1.5-2 servings)
     4) `Fruits` (per meal: 0-1.5 servings; 1 whole fruit = 1 serving)
     5) `Dairy` (per meal: 0-1.0 cup)
     6) `Oils, Fats & Nuts` (per meal: 1.0-2.5 servings; fried/braised dishes count higher)
     You MUST include all 6 groups in `food_group_assessments`. If `Soy, Fish, Eggs & Meat` or `Vegetables` is `too_little`, or `Whole Grains`/`Oils, Fats & Nuts` is `too_much`, reflect that in `cautions`!
   - Note: True allergens or CKD starfruit are ALWAYS `red` regardless of portion size.
1. **Red Light (`alerts` / `level="red"`) — Acute Risks to Avoid**:
   - Gout: high-purine foods (simmered meat broth, hotpot soup, organ meats, shellfish, dried fish, beer).
   - Hypertension: high-sodium items (meal sodium > 600 mg, pickles, salted eggs, cured meats, instant noodles, heavy salty soup/gravy).
   - Chronic Kidney Disease (CKD): starfruit (neurotoxic, strictly forbidden), high-potassium foods & concentrated broths (meat/veggie soup, banana, kiwi, dragon fruit, smoothies), high-sodium/phosphorus processed items.
   - **Food Allergens (STRICT RED LIGHT — NO HALLUCINATION)**:
     * The user's ONLY declared food allergens are: `{allergy_str}`.
     * Check every dish ONLY for hidden or direct presence of the user's declared allergens above (respecting official Taiwan FDA exemptions: e.g., lactitol excluded for milk; glucose syrup/maltodextrin/distilled alcohol excluded for gluten; refined soy oil/tocopherols/phytosterols excluded for soy; fish gelatin for vitamin/wine excluded for fish; sulfites >= 10 mg/kg SO2).
     * **CRITICAL**: NEVER invent, assume, or warn about an allergy that is NOT explicitly listed in `{allergy_str}` (for example, do NOT mention a milk/dairy/cheese allergy unless milk/dairy is listed in `{allergy_str}`; if `{allergy_str}` is `None`, emit ZERO allergy warnings). Any matching declared allergen MUST be marked `red` even in tiny amounts.
2. **Yellow Light (`cautions` / `level="yellow"`) — Portion Control & Order**:
   - Diabetes: high-GI refined carbs or sugary drinks -> advise eating vegetables and protein first and limiting refined carbs.
   - Hyperlipidemia: fried foods, fatty pork, pastries -> advise removing skin/fat and trimming oil.
   - BMI & Sarcopenia Awareness:
     * If Underweight (BMI < 18.5) or meal < 350 kcal or low protein (< 15 g without CKD), remind them not to undereat and suggest extra protein/healthy snacks to prevent muscle loss.
     * If Overweight/Obese (BMI >= 25) and meal > 750 kcal or high fat/sugar, advise trimming portions of refined starch/fried items while keeping lean protein and veggies.
3. **Green Light (`praises` / `level="green"`)**:
   - Praise steamed lean proteins, dark leafy vegetables, whole grains, and balanced calories/sodium.
4. **Spoken Voice Script (`speech_text`) Rules — MUST sound like a warm, caring family member talking at the dinner table**:
   - Use **clear, natural, conversational English** with short sentences (6-14 words per sentence) and commas/periods for natural TTS pacing.
   - Avoid robotic medical jargon (e.g., say "that broth is way too salty and rich, it could raise your blood pressure or trigger joint pain" instead of "excessive sodium and purines").
   - Start warmly with "{name}", praise any healthy dish first, gently warn about red/yellow items, and end kindly.
   - Length: **55-95 words**. **NO** markdown (`*`, `#`), bullets, parentheses, or emojis.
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

        raise RuntimeError(f"All Gemini candidate models failed: {last_err}")

    @classmethod
    def _resolve_allergen_keys(cls, selected_allergens: list[str]) -> list[str]:
        """Map user-provided allergen strings/labels/Chinese names to OFFICIAL_11_ALLERGENS keys."""
        matched_keys: list[str] = []
        alias_map = {
            "crustaceans": ("crustacean", "shrimp", "crab", "lobster", "shellfish", "甲殼", "蝦", "蟹"),
            "mango": ("mango", "芒果"),
            "peanuts": ("peanut", "花生"),
            "milk": ("milk", "dairy", "lactose", "羊奶", "牛奶", "乳"),
            "eggs": ("egg", "蛋"),
            "tree_nuts": ("tree nut", "nut", "almond", "walnut", "cashew", "堅果"),
            "sesame": ("sesame", "芝麻"),
            "gluten": ("gluten", "wheat", "grain", "麩質", "穀物", "麵"),
            "soybeans": ("soy", "soybean", "大豆", "黃豆"),
            "fish": ("fish", "魚"),
            "sulfites": ("sulfite", "sulphite", "sulfur dioxide", "亞硫酸鹽", "二氧化硫"),
        }
        for raw in selected_allergens:
            low = raw.lower()
            if low in cls.OFFICIAL_11_ALLERGENS and low not in matched_keys:
                matched_keys.append(low)
                continue
            for key, aliases in alias_map.items():
                if any(a in low for a in aliases) and key not in matched_keys:
                    matched_keys.append(key)
        return matched_keys

    @classmethod
    def _detect_allergens_in_dish(cls, dish_name: str, attrs: list[str], allergen_keys: list[str]) -> list[str]:
        """Return list of matched allergen labels for a dish, respecting official exemptions."""
        if not allergen_keys:
            return []
        text = (dish_name + " " + " ".join(attrs)).lower()
        hits: list[str] = []
        for key in allergen_keys:
            spec = cls.OFFICIAL_11_ALLERGENS[key]
            exemptions = spec.get("exemptions", ())
            if exemptions and any(ex in text for ex in exemptions):
                continue
            if any(kw in text for kw in spec["keywords"]):
                hits.append(spec["label"])
        return hits

    # =========================================================================
    # Local Clinical Safety Guardrails
    # =========================================================================
    def _apply_clinical_guardrails(
        self,
        conditions: list[str],
        allergies: list[str],
        dishes: list[dict],
        total_calories: Optional[float],
        total_sodium: Optional[float],
        total_potassium: Optional[float],
        total_sugar: Optional[float],
        total_protein: Optional[float],
        bmi_category: Optional[str],
        existing_alerts: list[str],
        existing_cautions: list[str],
    ) -> tuple[list[str], list[str]]:
        extra_alerts: list[str] = []
        extra_cautions: list[str] = []
        alerts_blob = " ".join(existing_alerts).lower()
        cautions_blob = " ".join(existing_cautions).lower()

        # 0. Official 11-Allergen Deterministic Guardrail
        allergen_keys = self._resolve_allergen_keys(allergies + conditions)
        if allergen_keys:
            for d in dishes:
                attrs = [str(a).lower() for a in d.get("attributes", [])]
                hits = self._detect_allergens_in_dish(d["name"], attrs, allergen_keys)
                for label in hits:
                    if d["name"].lower() not in alerts_blob:
                        extra_alerts.append(
                            f"[Allergen Guardrail] {d['name']} may contain '{label}', which conflicts with your reported food allergy."
                        )

        has_htn = self._has_condition(conditions, ("hypertension", "high blood pressure", "blood pressure", "高血壓", "血壓"))
        has_ckd = self._has_condition(conditions, ("kidney", "ckd", "renal", "腎臟", "腎病", "洗腎"))
        has_gout = self._has_condition(conditions, ("gout", "uric acid", "痛風", "尿酸"))
        has_dm = self._has_condition(conditions, ("diabetes", "diabetic", "blood sugar", "糖尿", "血糖"))

        if (has_htn or has_ckd) and total_sodium is not None and total_sodium > self.SODIUM_LIMIT_HYPERTENSION:
            if "sodium" not in alerts_blob and "salt" not in alerts_blob:
                extra_alerts.append(
                    f"[Safety Guardrail] Meal sodium ({int(round(total_sodium))} mg) exceeds the {self.SODIUM_LIMIT_HYPERTENSION} mg per-meal limit; avoid broth and extra sauces."
                )

        if has_ckd and total_potassium is not None and total_potassium > self.POTASSIUM_LIMIT_CKD:
            if "potassium" not in alerts_blob:
                extra_alerts.append(
                    f"[Safety Guardrail] Meal potassium ({int(round(total_potassium))} mg) exceeds {self.POTASSIUM_LIMIT_CKD} mg; avoid concentrated soups and high-potassium fruits."
                )

        if has_gout:
            for d in dishes:
                attrs = [str(a).lower() for a in d.get("attributes", [])]
                if d.get("purine") in ("high", "高") or any("purine" in a or "高普林" in a for a in attrs):
                    if d["name"].lower() not in alerts_blob and "purine" not in alerts_blob:
                        extra_alerts.append(
                            f"[Safety Guardrail] {d['name']} is marked high-purine and should be avoided to prevent a gout flare."
                        )

        if has_dm and total_sugar is not None and total_sugar > self.SUGAR_LIMIT_DIABETES:
            if "sugar" not in alerts_blob and "sugar" not in cautions_blob:
                extra_cautions.append(
                    f"[Safety Guardrail] Meal sugar ({total_sugar} g) is high; reduce sweet items and eat vegetables first."
                )

        min_cal = 500 if bmi_category == "Underweight" else self.CALORIE_MIN_SUGGESTED
        if total_calories is not None and 0 < total_calories < min_cal:
            if "sarcopenia" not in cautions_blob and "muscle" not in cautions_blob and "calorie" not in cautions_blob:
                extra_cautions.append(
                    f"[Safety Guardrail] Meal calories ({int(round(total_calories))} kcal) are low"
                    + (" for an underweight BMI" if bmi_category == "Underweight" else "")
                    + "; add a nutritious snack later to prevent muscle loss."
                )

        if not has_ckd and total_protein is not None and total_protein < self.PROTEIN_MIN_SARCOPENIA:
            if "protein" not in cautions_blob:
                extra_cautions.append(
                    f"[Safety Guardrail] Meal protein ({total_protein} g) is below {self.PROTEIN_MIN_SARCOPENIA} g; add steamed fish, eggs, or tofu to protect muscle mass."
                )

        return extra_alerts, extra_cautions

    @staticmethod
    def _friendly_ai_error(raw_err: str) -> str:
        low = (raw_err or "").lower()
        if "504" in low or "deadline" in low or "timed out" in low or "timeout" in low:
            return "Gemini AI timed out while the server was busy. Switched to local clinical safety rules; please try again shortly."
        if "429" in low or "quota" in low or "resource_exhausted" in low or "rate limit" in low:
            return "Gemini AI rate limit was reached. Switched to local clinical safety rules; please wait a moment and try again."
        if "api key" in low or "401" in low or "403" in low or "permission" in low:
            return "Gemini AI authentication failed. Switched to local clinical safety rules."
        if "connect" in low or "dns" in low or "network" in low or "socket" in low:
            return "Unable to connect to Gemini AI. Switched to local clinical safety rules."
        return "Gemini AI is temporarily unavailable. Switched to local clinical safety rules; please try again shortly."

    # =========================================================================
    # Local Offline Rule-Based Fallback Engine
    # =========================================================================
    def _evaluate_local_fallback(
        self,
        name: str,
        conditions: list[str],
        allergies: list[str],
        dishes: list[dict],
        total_calories: Optional[float],
        total_sodium: Optional[float],
        total_potassium: Optional[float],
        total_sugar: Optional[float],
        total_protein: Optional[float],
        daily_standards: dict[str, Any],
        fallback_reason: Optional[str] = None,
        partial_totals: Optional[dict[str, Any]] = None,
        not_found_items: Optional[list[str]] = None,
    ) -> dict:
        is_partial_nutrition = False
        if total_calories is None and isinstance(partial_totals, dict):
            total_calories = self._to_number(partial_totals.get("calories"))
            total_sodium = self._to_number(partial_totals.get("sodium")) if total_sodium is None else total_sodium
            total_potassium = self._to_number(partial_totals.get("potassium")) if total_potassium is None else total_potassium
            total_sugar = self._to_number(partial_totals.get("sugar")) if total_sugar is None else total_sugar
            total_protein = self._to_number(partial_totals.get("protein")) if total_protein is None else total_protein
            is_partial_nutrition = True

        has_htn = self._has_condition(conditions, ("hypertension", "high blood pressure", "blood pressure", "高血壓", "血壓"))
        has_ckd = self._has_condition(conditions, ("kidney", "ckd", "renal", "腎臟", "腎病", "洗腎"))
        has_gout = self._has_condition(conditions, ("gout", "uric acid", "痛風", "尿酸"))
        has_dm = self._has_condition(conditions, ("diabetes", "diabetic", "blood sugar", "糖尿", "血糖"))
        has_hl = self._has_condition(conditions, ("hyperlipidemia", "cholesterol", "high fat", "高血脂", "膽固醇"))
        allergen_keys = self._resolve_allergen_keys(allergies + conditions)

        bmi = daily_standards.get("bmi")
        bmi_category = daily_standards.get("bmi_category")

        alerts: list[str] = []
        cautions: list[str] = []
        praises: list[str] = []
        dish_assessments: list[dict] = []

        high_purine_kw = ("broth", "meat soup", "chicken soup", "hotpot", "organ", "liver", "shrimp", "crab", "shellfish", "clam", "oyster", "肉湯", "雞湯", "排骨湯", "火鍋", "內臟", "蝦", "蟹", "海鮮")
        high_sodium_kw = ("pickle", "salted", "cured", "bacon", "sausage", "ramen", "instant noodle", "braised", "soy sauce", "醬瓜", "豆腐乳", "鹹蛋", "臘肉", "香腸", "泡麵", "滷", "鹹菜", "筍乾", "醃")
        high_potassium_kw = ("starfruit", "banana", "kiwi", "dragon fruit", "smoothie", "concentrated soup", "broth", "楊桃", "香蕉", "奇異果", "火龍果", "濃湯", "肉湯", "菜湯")
        high_gi_sugar_kw = ("bubble tea", "milk tea", "soda", "cake", "pastry", "white porridge", "congee", "sweet", "sugar", "珍奶", "奶茶", "甜湯", "蛋糕", "白粥", "滷肉飯", "含糖")
        high_fat_kw = ("fried", "deep-fried", "pork belly", "fatty", "crispy", "炸", "排骨", "控肉", "豬腳", "五花肉", "肥肉")
        healthy_kw = ("steamed", "boiled", "blanched", "greens", "cabbage", "broccoli", "spinach", "fish", "sea bass", "tofu", "brown rice", "清蒸", "燙", "水煮", "清炒", "高麗菜", "地瓜葉", "菠菜", "青江菜", "鱸魚", "豆腐", "糙米")

        for d in dishes:
            raw_name = d["name"]
            d_name = str(d.get("display_name") or raw_name).strip()
            d_lower = f"{raw_name} {d_name}".lower()
            attrs = [str(a).lower() for a in d.get("attributes", [])]
            purine = str(d.get("purine", "")).lower()
            d_sodium = self._to_number(d.get("sodium")) or 0
            d_level = "green"
            reasons: list[str] = []

            if allergen_keys:
                hits = self._detect_allergens_in_dish(d_name, attrs, allergen_keys)
                for label in hits:
                    d_level = "red"
                    alerts.append(f"{d_name} may contain allergen '{label}' and must be avoided.")
                    reasons.append(f"Allergen alert: {label}")

            if has_gout and (purine in ("high", "高") or any("purine" in a or "高普林" in a for a in attrs) or any(k in d_lower for k in high_purine_kw)):
                d_level = "red"
                alerts.append(f"{d_name} is high in purines and may trigger a gout flare; avoid eating or drinking the broth.")
                reasons.append("High purine risk for gout")

            if has_ckd and (any("potassium" in a or "高鉀" in a or "高鈉" in a for a in attrs) or any(k in d_lower for k in high_potassium_kw)):
                d_level = "red"
                alerts.append(f"{d_name} poses a high potassium or toxin risk for chronic kidney disease; please avoid.")
                reasons.append("CKD potassium/toxin risk")

            if has_htn and (d_sodium > 300 or any("sodium" in a or "pickle" in a or "高鈉" in a or "醃漬" in a for a in attrs) or any(k in d_lower for k in high_sodium_kw)):
                d_level = "red"
                alerts.append(f"{d_name} is high in sodium and can spike blood pressure; skip or take only a tiny taste.")
                reasons.append("High sodium risk for hypertension")

            if has_dm and (any("high gi" in a or "sugar" in a or "高gi" in a or "含糖" in a for a in attrs) or any(k in d_lower for k in high_gi_sugar_kw)):
                if d_level != "red":
                    d_level = "yellow"
                cautions.append(f"{d_name} can raise blood sugar quickly; eat vegetables first and limit the portion.")
                reasons.append("Glycemic control caution")

            if has_hl and (any("fried" in a or "high fat" in a or "油炸" in a or "高脂" in a for a in attrs) or any(k in d_lower for k in high_fat_kw)):
                if d_level != "red":
                    d_level = "yellow"
                cautions.append(f"{d_name} is high in fat; remove skin/excess oil and keep the portion small.")
                reasons.append("Fat/cholesterol caution")

            if d_level == "green":
                if any("fiber" in a or "protein" in a or "高纖" in a or "蔬菜" in a for a in attrs) or any(k in d_lower for k in healthy_kw):
                    praises.append(f"{d_name} is light, nutritious, and great for healthy balance.")
                    reasons.append("Light, nutrient-rich whole food")
                else:
                    reasons.append("No acute risk detected; enjoy in balanced portions")

            dish_assessments.append({
                "name": d_name,
                "level": d_level,
                "reason": "; ".join(reasons),
            })

        if (has_htn or has_ckd) and total_sodium is not None and total_sodium > self.SODIUM_LIMIT_HYPERTENSION:
            alerts.append(f"Total meal sodium (~{int(round(total_sodium))} mg) exceeds the {self.SODIUM_LIMIT_HYPERTENSION} mg per-meal limit.")

        if has_ckd and total_potassium is not None and total_potassium > self.POTASSIUM_LIMIT_CKD:
            alerts.append(f"Total meal potassium (~{int(round(total_potassium))} mg) is too high for CKD.")

        if has_dm and total_sugar is not None and total_sugar > self.SUGAR_LIMIT_DIABETES:
            cautions.append(f"Added sugar (~{total_sugar} g) is high for diabetes; reduce sweet drinks or desserts.")

        sarcopenia_note = "Maintain balanced calories and quality protein each meal to protect muscle strength."
        if total_calories is not None and total_calories > 0:
            min_cal = 500 if bmi_category == "Underweight" else self.CALORIE_MIN_SUGGESTED
            max_cal = 700 if bmi_category in ("Overweight", "Obese") else self.CALORIE_MAX_SUGGESTED
            if total_calories < min_cal:
                cautions.append(f"Total calories (~{int(round(total_calories))} kcal) are low; add a healthy snack later to prevent muscle loss.")
                sarcopenia_note = f"At ~{int(round(total_calories))} kcal, this meal is light; consider milk, soy milk, or eggs later to prevent sarcopenia."
            elif total_calories > max_cal:
                cautions.append(f"Total calories (~{int(round(total_calories))} kcal) are high; consider eating half the rice or skipping fried sides.")
            else:
                praises.append(f"Total calories (~{int(round(total_calories))} kcal) are well-balanced for steady energy.")

        if not has_ckd and total_protein is not None and total_protein < self.PROTEIN_MIN_SARCOPENIA:
            cautions.append(f"Protein (~{total_protein} g) is slightly low; add fish, tofu, or eggs to prevent muscle loss.")
            sarcopenia_note = f"Protein is ~{total_protein} g; aim for at least {self.PROTEIN_MIN_SARCOPENIA}-20 g per meal to protect muscle mass."

        if alerts:
            level = "red"
        elif cautions:
            level = "yellow"
        else:
            level = "green"

        overall_status, status_color = self.STATUS_MAP[level]

        speech_parts = [f"Hi {name}, your meal is ready."]
        if praises:
            speech_parts.append(praises[0])
        if alerts:
            speech_parts.append("Please watch out: " + alerts[0])
        elif cautions:
            speech_parts.append("Just a small tip: " + cautions[0])
        speech_parts.append("Enjoy your meal and take your time.")
        speech_text = self._clean_speech_text(" ".join(speech_parts))

        engine_label = "Local Offline Rule Engine"
        if fallback_reason:
            engine_label = "Local Rule Fallback (AI temporarily unavailable)"

        # Do NOT invent fake calorie/sodium numbers when both Member C and Gemini AI are unavailable.
        # Instead, return partial DB totals if matched dishes exist, or None, with clean user-facing notices.
        errors: list[str] = []
        if not self.use_ai:
            if total_calories is None or total_sodium is None:
                errors.append("AI analysis is turned off and complete nutrition data is unavailable in the local database.")
        elif not self.api_key:
            errors.append("Gemini API key is not configured; using local clinical safety rules.")
        elif fallback_reason:
            errors.append(self._friendly_ai_error(fallback_reason))

        if is_partial_nutrition and not_found_items:
            cautions.append(
                f"Nutrition totals reflect only locally matched items; unmatched dish(es) ({', '.join(not_found_items)}) could not be estimated while AI was unavailable."
            )
        elif total_calories is None or total_sodium is None:
            cautions.append("Complete calorie and sodium totals could not be calculated while AI was unavailable; please retry in a moment.")

        cal_val = int(round(total_calories)) if total_calories is not None else None
        sod_val = int(round(total_sodium)) if total_sodium is not None else None
        meal_share = self._compute_daily_share(cal_val, sod_val, total_protein, daily_standards)
        cal_status = self._classify_calorie_balance(cal_val, daily_standards["daily_calories_kcal"])
        food_groups = self._estimate_food_groups_offline(dishes)

        return {
            "overall_level": level,
            "overall_status": overall_status,
            "status_color": status_color,
            "total_calories": cal_val,
            "total_sodium": sod_val,
            "total_potassium": int(round(total_potassium)) if total_potassium is not None else None,
            "total_sugar": round(total_sugar, 1) if total_sugar is not None else None,
            "total_protein": round(total_protein, 1) if total_protein is not None else None,
            "is_nutrition_estimated": False,
            "is_partial_nutrition": is_partial_nutrition,
            "errors": errors,
            "bmi": bmi,
            "bmi_category": bmi_category,
            "bmi_advice": self._default_bmi_advice(bmi, bmi_category),
            "daily_recommended_intake": daily_standards,
            "meal_share_of_daily": meal_share,
            "calorie_balance_status": cal_status,
            "food_group_assessments": food_groups,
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
        for ch in ("*", "#", "`", "[", "]", "🔴", "🟡", "🟢", "📢"):
            cleaned = cleaned.replace(ch, "")
        return " ".join(cleaned.split())

    # =========================================================================
    # Senior-Friendly Speech Synthesis (Edge-TTS + optional ffmpeg EQ boost)
    # =========================================================================
    async def generate_voice_async(
        self,
        text: str,
        output_path: str,
        enable_eq: bool = True,
    ) -> str:
        """
        Asynchronously synthesize a senior-friendly MP3 audio file via Edge-TTS.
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
        """Apply +4dB mid-low frequency boost (500Hz-1500Hz) if ffmpeg is installed."""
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
        Synchronous wrapper for voice generation (safe inside Streamlit or CLI scripts).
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
