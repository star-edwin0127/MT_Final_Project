## Group3 : 銀髮好「食」光 🥣

AI 長者餐點安全小幫手　|　An AI Meal-Safety Assistant for Older Adults

Take a photo of your meal -> Recognize the food -> Calculate nutritional values -> Provide personalized red, yellow, and green health advice based on medical history, with voice guidance for seniors.

---

## Member:

411410051   金晴宇
413530033   江鯉庭
413410033   黃方柔
413410057   林俞馨
413410069   呂慈玟

---

## 💡 Design Concept

Taiwan has become a super-aged society. Many older adults have chronic diseases, such as the **Three Highs** (high blood pressure, high blood sugar, and high cholesterol), as well as gout and kidney disease.

For these seniors, **eating the wrong food can make their health conditions worse**. However, many do not actively check which foods they should eat or avoid. Some seniors also live alone without anyone to remind them.

On the other hand, eating too little can also be dangerous. Poor nutrition may lead to **sarcopenia (muscle loss)** in older adults.

Therefore, we aim to create an assistant that is **easy to use without any learning required — just take a photo**.

1. **Food Safety Check:** Automatically recognizes meals and checks whether they contain foods that conflict with the user's dietary restrictions.
2. **Easy to Understand:** Uses red, yellow, and green lights instead of complicated numbers and medical terms, along with voice guidance.
3. **Personalized Advice:** The same meal may trigger different warnings for people with high blood pressure, gout, or kidney disease.
4. **Safety First:** AI provides personalized recommendations, while built-in local rules act as an additional safety layer to prevent important health risks from being overlooked.

---

## ✨ Key Features

| Feature | Description |
|---|---|
| 📷 **AI Food Recognition** | Take or upload a photo to identify ingredients and cooking methods (braising, steaming, pan-frying, stir-frying, and deep-frying). Users can review and edit the results before analysis. |
| 📊 **Reliable Nutrition Data** | Calories and nutrients are based on Taiwan's official Food Composition Database. Nutritional values are calculated based on ingredient weights, with additional calories from cooking oil and seasonings estimated. |
| 🚦 **Personalized Health Advice** | Red, yellow, and green indicators are provided for each dish and the entire meal, based on health conditions (high blood pressure, gout, diabetes, kidney disease, high cholesterol, etc.). Also alerts users when portions are too large or too small to help prevent sarcopenia. |
| 🔊 **Elderly-Friendly Design** | Voice guidance, simple language, and an easy-to-use interface with large buttons and text. |

---

## 👣 How to Use the App

1. **Set Up Profile:** Enter the senior's name and health information (medical history and notes).
2. **Take a Photo:** Take or upload a photo of the meal.
3. **Review & Edit:** Check the recognized ingredients, weights, and cooking methods, and make changes if needed.
4. **Analyze:** The system calculates nutritional values and checks potential health risks.
5. **View Results & Listen to Advice:** Check the red, yellow, and green indicators, read the recommendations, and play the voice guidance.

---

## 🚀 How to run


---

## 📁 Project Structure

MT_Final_Project/
├── branch_A/            # Streamlit Web Interface (page.py)
├── branch_B/            # Image Preprocessing & AI Food Recognition
├── branch_C/            # Nutrition Analysis (build_db.py, nutrition.py)
├── branch_D/            # Personalized Dietary Recommendations (dietary_advisor.py)
├── tests/               # Integration Tests
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md

---

## 👥 Team Responsibilities

| Team Member      | Responsibility                       | Specific Tasks                                                                              | Technologies                                    |
| ---------------- | ------------------------------------ | ------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| 黃方柔 (A) | Frontend Interface Design            | Senior profile input, photo uploads, and analysis results page                              | Streamlit, Python                               |
| 金晴宇 (B) | AI Image Recognition                 | Image preprocessing, Vision AI integration, and food recognition                            | Python, OpenCV, AI API                          |
| 呂慈玟 (C) | Nutrition Analysis                   | Building the food nutrition database and calculating calories and nutrients                 | Python, CSV / SQLite                            |
| 江鯉庭 (D) | Personalized Dietary Recommendations | Generating health alerts and voice guidance based on health profiles and nutritional intake | Python, Gemini, Rule-based Algorithms, Edge-TTS |
| 林俞馨 (E) | System Integration & Testing         | Integrating modules, storing dietary records, testing, and debugging                        | Python, SQLite, GitHub                          |

---

## ⚠️ Known Limitations

- Food weights estimated by AI from photos are **approximations**, not actual measurements.
- Additional oil, salt, and sauces used in cooking are **roughly estimated** based on cooking methods. Nutritional values are for reference only.
- If an ingredient is not found in the database, AI estimates the nutritional values of the entire meal.
- The database does not include purine information, so gout-related warnings mainly rely on food-name rules and AI analysis.
- Nutritional thresholds are simplified settings and have not yet been clinically validated.

---

## 🩺 Disclaimer & Privacy

**Disclaimer:** This project is developed for a course assignment and provides general dietary guidance only. It **cannot replace professional medical or nutritional advice**. Seniors with medical conditions should always follow their doctors' recommendations.

**Privacy:** Photos are processed in memory and are not saved as files. Only when users click "Start AI Recognition" will the processed photos be sent to Google Gemini for recognition.

---

## 📚 Data Sources & Acknowledgments

- **Nutrition Data:** Taiwan Food Composition Database, provided by the Taiwan Food and Drug Administration (TFDA), Ministry of Health and Welfare (Government Open Data).
