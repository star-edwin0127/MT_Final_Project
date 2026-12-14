# ===== 1. 匯入套件與組員模組 =====
import json
import os
import tempfile
import time
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image, ImageOps
import streamlit as st
import streamlit.components.v1 as components

_ROOT_DIR = Path(__file__).resolve().parent
load_dotenv(_ROOT_DIR / ".env")
load_dotenv(_ROOT_DIR / "member_b" / ".env")

from member_b import recognize_food, build_meal
from nutrition import build_meal_data, build_meal_data_from_b
from dietary_advisor import DietaryAdvisor

# ===== 2. 高對比高齡友善外觀 + 防止瀏覽器自動翻譯破壞 React DOM (removeChild 錯誤) =====
st.set_page_config(page_title='CarePlate - AI Nutrition Assistant', page_icon='🥗', layout='wide')
components.html(
    """
    <script>
      try {
        const doc = window.parent.document;
        doc.documentElement.setAttribute('translate', 'no');
        doc.documentElement.classList.add('notranslate');
        if (!doc.querySelector('meta[name="google"]')) {
          const meta = doc.createElement('meta');
          meta.name = 'google';
          meta.content = 'notranslate';
          doc.head.appendChild(meta);
        }
        if (!doc.__careplateBlurHook) {
          doc.__careplateBlurHook = true;
          doc.addEventListener('mousedown', (ev) => {
            const btn = ev.target && ev.target.closest ? ev.target.closest('button') : null;
            const active = doc.activeElement;
            if (btn && active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA') && active !== btn) {
              active.blur();
            }
          }, true);
        }
      } catch (e) {}
    </script>
    """,
    height=0,
)
st.markdown('''<style>
.stApp {
    background-color: #FFFDF7 !important;
    color: #1F1A17 !important;
}
[data-testid="stDeployButton"],
[data-testid="stMainMenu"],
#MainMenu,
[data-testid="stStatusWidget"],
[data-testid="stToolbar"] {
    display: none !important;
}
.block-container {max-width: 1400px; padding-top: 2rem;}
h1, h2, h3, h4 {color: #2B2118 !important; font-weight: 800 !important;}
p, label, span, div[data-testid="stWidgetLabel"] p, div[data-testid="stMarkdownContainer"] p {
    color: #1F1A17 !important;
    font-size: 18px !important;
}
div[data-testid="stCaptionContainer"] p {
    color: #4A3F35 !important;
    font-size: 15px !important;
}
input, textarea, select,
div[data-baseweb="input"] > div,
div[data-baseweb="base-input"] > input,
div[data-baseweb="select"] > div {
    background-color: #FFFFFF !important;
    color: #1F1A17 !important;
    border-color: #4A3F35 !important;
}
button[aria-label="Decrement"], button[aria-label="Increment"],
div[data-testid="stNumberInput"] button {
    background-color: #EFEAE1 !important;
    color: #1F1A17 !important;
    border-color: #4A3F35 !important;
}
.stButton button, .stFormSubmitButton button {
    background-color: #2E6F4E !important;
    color: #FFFFFF !important;
    border-radius: 12px !important;
    min-height: 50px !important;
    font-weight: 700 !important;
    border: none !important;
    padding: 0 14px !important;
}
.stButton button p, .stFormSubmitButton button p {
    color: #FFFFFF !important;
    font-size: 16px !important;
    white-space: nowrap !important;
}
.stButton button:disabled, .stFormSubmitButton button:disabled,
.stButton button[disabled], .stFormSubmitButton button[disabled] {
    background-color: #DCD6CA !important;
    color: #7A7267 !important;
    border: 1.5px solid #C5BEB0 !important;
    opacity: 0.78 !important;
    cursor: not-allowed !important;
}
.stButton button:disabled p, .stFormSubmitButton button:disabled p,
.stButton button[disabled] p, .stFormSubmitButton button[disabled] p {
    color: #7A7267 !important;
}
section[data-testid="stFileUploaderDropzone"] {
    background-color: #FFFFFF !important;
    color: #1F1A17 !important;
    border: 2px dashed #4A3F35 !important;
    border-radius: 12px !important;
}
section[data-testid="stFileUploaderDropzone"] span,
section[data-testid="stFileUploaderDropzone"] small,
section[data-testid="stFileUploaderDropzone"] p,
section[data-testid="stFileUploaderDropzone"] div {
    color: #1F1A17 !important;
}
section[data-testid="stFileUploaderDropzone"] button[data-testid="stBaseButton-secondary"] {
    background-color: #2E6F4E !important;
    color: #FFFFFF !important;
    border-radius: 8px !important;
    border: none !important;
}
section[data-testid="stFileUploaderDropzone"] button[data-testid="stBaseButton-secondary"] *,
section[data-testid="stFileUploaderDropzone"] button[data-testid="stBaseButton-secondary"] svg {
    color: #FFFFFF !important;
    fill: #FFFFFF !important;
}
div[data-testid="stCheckbox"] label p {
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
    line-height: 1.3 !important;
}
div[data-testid="stFileUploaderFile"] > div:first-child {
    background-color: #EFEAE1 !important;
    border-radius: 6px !important;
}
div[data-testid="stFileUploaderFile"] > div:first-child svg {
    fill: none !important;
    stroke: #2E6F4E !important;
    color: #2E6F4E !important;
}
div[data-testid="stFileUploaderDeleteBtn"] button,
section[data-testid="stFileUploaderDropzone"] button[aria-label*="Remove"],
section[data-testid="stFileUploaderDropzone"] button[aria-label*="Delete"] {
    background-color: transparent !important;
    color: #2B2118 !important;
    border: none !important;
}
div[data-testid="stFileUploaderDeleteBtn"] button *,
div[data-testid="stFileUploaderDeleteBtn"] button svg,
section[data-testid="stFileUploaderDropzone"] button[aria-label*="Remove"] svg,
section[data-testid="stFileUploaderDropzone"] button[aria-label*="Delete"] svg {
    color: #2B2118 !important;
    fill: #2B2118 !important;
}
div[data-testid="stAlert"] {
    background-color: #EEF4F0 !important;
    border: 1.5px solid #2E6F4E !important;
    color: #1F1A17 !important;
    border-radius: 10px !important;
}
div[data-testid="stAlert"] p, div[data-testid="stAlert"] div {
    color: #1F1A17 !important;
}
.bmi-box {
    background-color: #F4EFE6;
    border: 2px solid #2B2118;
    border-left: 8px solid #2E6F4E;
    padding: 14px 18px;
    border-radius: 10px;
    color: #1F1A17;
    font-size: 20px;
    font-weight: 700;
    margin: 10px 0 16px 0;
}
.metric-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
    margin-bottom: 12px;
}
.metric-card {
    background: #F6F2EA;
    border: 1.5px solid #D9D1C3;
    border-radius: 10px;
    padding: 10px 10px;
    color: #1F1A17;
}
.metric-card-label {
    font-size: 13px;
    font-weight: 700;
    color: #4A3F35;
    margin-bottom: 3px;
    word-break: normal;
    overflow-wrap: normal;
}
.metric-card-val {
    font-size: 21px;
    font-weight: 800;
    color: #1F1A17;
    line-height: 1.2;
}
.metric-card-sub {
    font-size: 13px;
    color: #2E6F4E;
    font-weight: 600;
    margin-top: 4px;
    line-height: 1.3;
    word-break: break-word;
}
.dish-card {
    padding: 12px 16px;
    border-radius: 10px;
    margin-bottom: 8px;
    border-left: 6px solid;
    background: #F6F2EA;
    color: #1F1A17;
}
</style>''', unsafe_allow_html=True)

DISEASES = {
    'Hypertension': 'Hypertension',
    'Gout': 'Gout',
    'Chronic Kidney Disease (CKD)': 'Chronic Kidney Disease (CKD)',
    'Diabetes': 'Diabetes',
    'Hyperlipidemia': 'Hyperlipidemia',
    'Fatty Liver': 'Fatty Liver',
    'GERD': 'GERD',
    'Lactose Intolerance': 'Lactose Intolerance',
    'Celiac Disease': 'Celiac Disease',
}

ALLERGIES = {
    '🦐 Crustaceans': ('Crustaceans & products (shrimp, crab, lobster)', 'Shrimp, crab, lobster & products'),
    '🥭 Mango': ('Mango & products', 'Fresh mango, dried mango & products'),
    '🥜 Peanuts': ('Peanuts & products', 'Peanuts, peanut oil & peanut butter'),
    '🥛 Cow & Goat Milk': ("Milk / goat's milk & products (excl. lactitol)", 'Milk, cheese, butter & dairy (excl. lactitol)'),
    '🥚 Eggs': ('Eggs & products', 'Eggs & egg-based ingredients'),
    '🌰 Tree Nuts': ('Tree nuts & products (almond, walnut, cashew, etc.)', 'Almond, walnut, cashew & tree nuts'),
    '🌱 Sesame': ('Sesame & products', 'Sesame seeds, sesame oil & paste'),
    '🌾 Gluten-containing Cereals': ('Gluten-containing grains & products (excl. glucose syrup, maltodextrin, alcohol)', 'Wheat, barley, rye & oats'),
    '🫘 Soybeans': ('Soybeans & products (excl. refined soy oil, tocopherols, phytosterols)', 'Tofu, soy sauce, soy milk & miso'),
    '🐟 Fish': ('Fish & products (excl. fish gelatin for vitamin/wine use)', 'Fish & fish-based sauces/products'),
    '🧪 Sulfites': ('Sulfites (>= 10 mg/kg SO2 residue: dried fruits, wine, pickled/bleached items)', '≥ 10 mg/kg SO2 (dried fruit, wine, pickles)'),
}

COOKING_METHODS = ('', 'Boiled', 'Steamed', 'Pan-fried', 'Stir-fried', 'Deep-fried', 'Braised')
_COOKING_ZH_TO_EN = {
    '煮': 'Boiled',
    '蒸': 'Steamed',
    '煎': 'Pan-fried',
    '炒': 'Stir-fried',
    '炸': 'Deep-fried',
    '滷': 'Braised',
}

PROFILE_PATH = Path.home() / '.careplate' / 'profile.json'
PROFILE_KEYS = ('name', 'age', 'height', 'weight', 'conditions', 'other_condition', 'allergies', 'other_allergy', 'use_ai')

# ===== 3. 初始化與讀取個人檔案 =====
S = st.session_state
for k, v in dict(
    page=1, name='', age=65, height=160.0, weight=60.0,
    conditions=['None'], other_condition='', allergies=['None'], other_allergy='',
    use_ai=True, photos=[], preserved_photos=[], last_live_uploads=[], cam_photos=[], version=0,
    foods=[], rec_status=None, rec_message='', skipped_photo_warnings=[],
    manual_seq=1,
    manual_items=[{'id': 1, 'name': 'White rice', 'grams': 160.0, 'cooking': 'Boiled'}],
    meal_data=None, result=None, audio=None,
).items():
    if k not in S:
        S[k] = v

if 'profile_loaded' not in S:
    S.profile_loaded = True
    try:
        saved = json.loads(PROFILE_PATH.read_text(encoding='utf-8'))
        if saved.get('name') and all(k in saved for k in PROFILE_KEYS):
            for k in PROFILE_KEYS:
                S[k] = saved[k]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError):
        st.warning('Saved profile could not be read. Please set up your profile again.')

S.use_ai = True
old_labels = {
    'High Blood Pressure': 'Hypertension',
    'High Cholesterol': 'Hyperlipidemia',
    'Chronic Kidney Disease': 'Chronic Kidney Disease (CKD)',
}
S.conditions = [old_labels.get(x, x) for x in S.conditions]
if not S.conditions and not S.other_condition:
    S.conditions = ['None']
if not S.allergies and not S.other_allergy:
    S.allergies = ['None']
for idx, item in enumerate(S.manual_items):
    if 'id' not in item:
        S.manual_seq = max(int(S.get('manual_seq', 1)), idx + 1)
        item['id'] = S.manual_seq
    if item.get('cooking') in _COOKING_ZH_TO_EN:
        item['cooking'] = _COOKING_ZH_TO_EN[item['cooking']]
if S.page == 5:
    S.page = 4


@st.cache_resource
def get_advisor(use_ai: bool):
    return DietaryAdvisor(use_ai=use_ai, speech_rate='-8%')


def save_profile():
    PROFILE_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=PROFILE_PATH.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump({k: S[k] for k in PROFILE_KEYS}, f, ensure_ascii=False, indent=2)
        except Exception:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, PROFILE_PATH)
    finally:
        temp.unlink(missing_ok=True)


def go(n):
    S.page = n
    st.rerun()


def _stash_live_uploads():
    """Preserve currently uploaded photos when leaving Upload Photos (radio or top-nav switch)."""
    if S.last_live_uploads:
        existing = set(S.preserved_photos)
        for raw in S.last_live_uploads:
            if raw not in existing:
                S.preserved_photos.append(raw)
                existing.add(raw)
        S.last_live_uploads = []


def reset():
    S.photos = []
    S.preserved_photos = []
    S.last_live_uploads = []
    S.cam_photos = []
    S.skipped_photo_warnings = []
    S.result = None
    S.meal_data = None
    S.foods = []
    S.rec_status = None
    S.rec_message = ''
    S.audio = None
    S.version += 1


def _sync_current_page_state():
    """Persist live widget inputs from Page 1, 2, or 3 into S before switching tabs via top nav."""
    if S.page == 3:
        _stash_live_uploads()
    elif S.page == 1:
        if 'p1_name' in S:
            S.name = str(S['p1_name']).strip()
        if 'p1_age' in S:
            S.age = int(S['p1_age'])
        if 'p1_height' in S:
            S.height = float(S['p1_height'])
        if 'p1_weight' in S:
            S.weight = float(S['p1_weight'])
        disease_keys = list(DISEASES.keys())
        other_c = str(S.get('p1_other_cond', S.other_condition)).strip()
        picked = [opt for i, opt in enumerate(disease_keys) if S.get(f'disease_{i}')]
        if picked or other_c:
            S.conditions = picked
            S.other_condition = other_c
        elif S.get('cond_none_cb'):
            S.conditions = ['None']
            S.other_condition = ''
    elif S.page == 2:
        allergy_keys = list(ALLERGIES.keys())
        other_a = str(S.get('p2_other_allergy', S.other_allergy)).strip()
        picked = [opt for i, opt in enumerate(allergy_keys) if S.get(f'allergy_{i}')]
        if picked or other_a:
            S.allergies = picked
            S.other_allergy = other_a
        elif S.get('allergy_none_cb'):
            S.allergies = ['None']
            S.other_allergy = ''


def image_from_bytes(raw_bytes: bytes):
    return ImageOps.exif_transpose(Image.open(BytesIO(raw_bytes))).convert('RGB')


def valid(selected, other):
    return bool(selected or other.strip()) and not ('None' in selected and (len(selected) > 1 or other.strip()))


def _has_cjk(text: str) -> bool:
    return any('\u4e00' <= ch <= '\u9fff' for ch in text)


def _lookup_manual_bilingual(name_input: str) -> tuple[str, str]:
    """Resolve a single EN or ZH food input into (display_en, name_zh) for Member B & C."""
    cleaned = ' '.join(name_input.strip().split())
    if _has_cjk(cleaned):
        # Chinese input: check member_b known English map, else keep safe ASCII placeholder for display_name
        from member_b.integration import _ENGLISH_NAMES
        en = _ENGLISH_NAMES.get(cleaned, '')
        if not en:
            # Try C's en_alias reverse lookup
            en = f'Dish ({cleaned})'
        return en, cleaned
    # English input: check member_b or C's en_alias table
    from member_b.integration import _CHINESE_NAMES, normalize_ingredient_name
    try:
        norm = normalize_ingredient_name(cleaned)
    except ValueError:
        norm = cleaned
    zh = _CHINESE_NAMES.get(norm, '')
    if not zh:
        try:
            from nutrition import find_food
            row = find_food(cleaned)
            if row is not None:
                zh = row['name']
        except Exception:
            pass
    return norm, zh


def _recognize_with_retry(raw_bytes: bytes) -> dict:
    """Call Member B recognize_food with automatic model failover & retry (compatible with both old & main member_b)."""
    attempts = ['gemini-3.5-flash-lite', 'gemini-3.5-flash', 'gemini-3.5-flash-lite']
    retryable_codes = {'api_error', 'upstream_error', 'timeout', 'rate_limited', 'invalid_response', 'empty_response', 'model_unavailable'}
    last_rec = {}
    for idx, model_name in enumerate(attempts):
        rec = recognize_food(raw_bytes, model=model_name)
        last_rec = rec
        status = rec.get('status')
        if rec.get('dishes') or status == 'no_food':
            return rec
        if status == 'error':
            is_retryable = bool(rec.get('retryable')) or (rec.get('error_code') in retryable_codes)
            if not is_retryable:
                return rec
        if idx + 1 < len(attempts):
            time.sleep(0.8)
    return last_rec


def run_nutrition_and_safety(food_rows: list[dict], source: str):
    """Run Member B -> Member C -> Member D pipeline (or direct Member C -> D for manual entry)."""
    if source == 'manual':
        manual_items_for_c = []
        for row in food_rows:
            raw_name = str(row.get('name') or row.get('name_zh') or '').strip()
            grams = float(row.get('grams') or 100.0)
            cooking = str(row.get('cooking') or '').strip()
            if not raw_name:
                continue
            manual_items_for_c.append({
                'name': raw_name,
                'portion': f'{grams:g}g',
                'cooking': cooking,
            })
        meal_data = build_meal_data(manual_items_for_c)
    else:
        rows_for_b = []
        cooking_by_key = {}
        for row in food_rows:
            en_name = str(row.get('name') or '').strip()
            zh_name = str(row.get('name_zh') or '').strip()
            grams = float(row.get('grams') or 100.0)
            cooking = str(row.get('cooking') or '').strip()
            if not en_name and not zh_name:
                continue
            item = {
                'name': en_name or zh_name,
                'grams': grams,
                'weight_source': row.get('weight_source', 'ai_estimate'),
            }
            if zh_name:
                item['name_zh'] = zh_name
            if en_name:
                item['display_name'] = en_name
            rows_for_b.append(item)
            if cooking:
                cooking_by_key[zh_name or en_name] = cooking
                cooking_by_key[en_name] = cooking

        b_meal = build_meal(rows_for_b, source=source)
        for d in b_meal['dishes']:
            c_method = cooking_by_key.get(d['name']) or cooking_by_key.get(d.get('display_name', ''))
            if c_method:
                d['cooking'] = c_method

        meal_data = build_meal_data_from_b(b_meal)

    S.meal_data = meal_data

    conditions = [DISEASES[x] for x in S.conditions if x in DISEASES]
    if S.other_condition:
        conditions.append(S.other_condition)
    allergies = [ALLERGIES[x][0] for x in S.allergies if x in ALLERGIES]
    if S.other_allergy:
        allergies.append(S.other_allergy)

    profile = {
        'name': S.name or 'Friend',
        'conditions': conditions,
        'allergies': allergies,
        'height_cm': S.height,
        'weight_kg': S.weight,
    }
    S.result = get_advisor(S.use_ai).evaluate_meal(profile, meal_data)
    S.audio = None


# ===== 4. 共用標題與可點擊的四頁導覽列 =====
st.title('🥗 CarePlate — AI Nutrition Assistant')
st.write('Eat smarter, live healthier.')
nav_cols = st.columns(4)
step_labels = ['1. Profile', '2. Allergies', '3. Photo', '4. Results']
for idx, (col, label) in enumerate(zip(nav_cols, step_labels), start=1):
    is_current = (S.page == idx)
    btn_label = f'▶ {label}' if is_current else label
    disabled = (idx == 4 and not S.result)
    if col.button(btn_label, key=f'top_nav_{idx}', use_container_width=True, disabled=disabled):
        _sync_current_page_state()
        S.page = idx
        st.rerun()
st.divider()

# ===== 第一頁：個人資料與疾病（即時互斥：選 None 自動清除其他疾病與 Other） =====
if S.page == 1:
    disease_keys = list(DISEASES.keys())

    def _on_none_cond_change():
        if st.session_state.get('cond_none_cb'):
            for i in range(len(disease_keys)):
                st.session_state[f'disease_{i}'] = False
            st.session_state['p1_other_cond'] = ''

    def _on_disease_change():
        if any(st.session_state.get(f'disease_{i}') for i in range(len(disease_keys))) or st.session_state.get('p1_other_cond', '').strip():
            st.session_state['cond_none_cb'] = False

    if 'cond_none_cb' not in S:
        S['cond_none_cb'] = ('None' in S.conditions)
    for i, opt in enumerate(disease_keys):
        if f'disease_{i}' not in S:
            S[f'disease_{i}'] = (opt in S.conditions)
    if 'p1_other_cond' not in S:
        S['p1_other_cond'] = S.other_condition
    if any(st.session_state.get(f'disease_{i}') for i in range(len(disease_keys))) or st.session_state.get('p1_other_cond', '').strip():
        st.session_state['cond_none_cb'] = False

    left, right = st.columns([1, 1.2], gap='large')
    with left:
        st.header('👤 Personal Information')
        name_val = st.text_input('Full Name', value=S.name, key='p1_name')
        age_val = st.number_input('Age', min_value=1, max_value=120, value=int(S.age), step=1, key='p1_age')
        a, b = st.columns(2)
        height_val = a.number_input('Height (cm)', min_value=30.0, max_value=250.0, value=float(S.height), step=0.1, format='%.1f', key='p1_height')
        weight_val = b.number_input('Weight (kg)', min_value=2.0, max_value=300.0, value=float(S.weight), step=0.1, format='%.1f', key='p1_weight')
        bmi_val, bmi_cat = DietaryAdvisor.calculate_bmi(height_val, weight_val)
        if bmi_val is not None:
            st.markdown(f"<div class='bmi-box'>BMI: {bmi_val} ({bmi_cat})</div>", unsafe_allow_html=True)

    with right:
        st.header('❤️ Health Conditions')
        st.checkbox('None', key='cond_none_cb', on_change=_on_none_cond_change)
        d_cols = st.columns(2)
        for i, opt in enumerate(disease_keys):
            with d_cols[i % 2]:
                st.checkbox(opt, key=f'disease_{i}', on_change=_on_disease_change)
        other_cond = st.text_input('Other Health Conditions (Optional)', key='p1_other_cond', on_change=_on_disease_change)

    cond_vals = ['None'] if (
        st.session_state.get('cond_none_cb')
        and not other_cond.strip()
        and not any(st.session_state.get(f'disease_{i}') for i in range(len(disease_keys)))
    ) else [
        opt for i, opt in enumerate(disease_keys) if st.session_state.get(f'disease_{i}')
    ]

    _, _, col_next = st.columns([1, 1.2, 1.8])
    if col_next.button('Next: Food Allergies →', type='primary', use_container_width=True):
        if not name_val.strip() or not valid(cond_vals, other_cond):
            st.warning('Please enter your name and select at least one condition or None.')
        else:
            S.name = name_val.strip()
            S.age = int(age_val)
            S.height = float(height_val)
            S.weight = float(weight_val)
            S.conditions = cond_vals
            S.other_condition = other_cond.strip()
            S.result = None
            S.audio = None
            go(2)

# ===== 第二頁：十一類過敏原（即時互斥：選無過敏自動清除其他過敏原與 Other） =====
elif S.page == 2:
    allergy_keys = list(ALLERGIES.keys())

    def _on_none_allergy_change():
        if st.session_state.get('allergy_none_cb'):
            for i in range(len(allergy_keys)):
                st.session_state[f'allergy_{i}'] = False
            st.session_state['p2_other_allergy'] = ''

    def _on_allergy_change():
        if any(st.session_state.get(f'allergy_{i}') for i in range(len(allergy_keys))) or st.session_state.get('p2_other_allergy', '').strip():
            st.session_state['allergy_none_cb'] = False

    if 'allergy_none_cb' not in S:
        S['allergy_none_cb'] = ('None' in S.allergies)
    for i, opt in enumerate(allergy_keys):
        if f'allergy_{i}' not in S:
            S[f'allergy_{i}'] = (opt in S.allergies)
    if 'p2_other_allergy' not in S:
        S['p2_other_allergy'] = S.other_allergy
    if any(st.session_state.get(f'allergy_{i}') for i in range(len(allergy_keys))) or st.session_state.get('p2_other_allergy', '').strip():
        st.session_state['allergy_none_cb'] = False

    st.header('⚠️ Food Allergies')
    st.write('Select all that apply (11 Official Allergen Categories).')
    st.checkbox('No Known Food Allergies', key='allergy_none_cb', on_change=_on_none_allergy_change)
    cols = st.columns(3, gap='medium')
    for i, (label, (_, desc)) in enumerate(ALLERGIES.items()):
        with cols[i % 3]:
            with st.container(border=True):
                st.checkbox(label, key=f'allergy_{i}', on_change=_on_allergy_change)
                st.caption(desc)
    other = st.text_input('Other Food Allergies (Optional)', key='p2_other_allergy', on_change=_on_allergy_change)
    st.caption('A photo cannot confirm hidden ingredients, sulfite levels, or cross-contact.')

    selected = ['None'] if (
        st.session_state.get('allergy_none_cb')
        and not other.strip()
        and not any(st.session_state.get(f'allergy_{i}') for i in range(len(allergy_keys)))
    ) else [
        opt for i, opt in enumerate(allergy_keys) if st.session_state.get(f'allergy_{i}')
    ]

    _, _, col_next = st.columns([1, 1.2, 1.8])
    if col_next.button('Next: Take a Photo →', type='primary', use_container_width=True):
        if not valid(selected, other):
            st.warning('Please select at least one allergy or No Known Food Allergies.')
        else:
            S.allergies = selected
            S.other_allergy = other.strip()
            S.use_ai = True
            try:
                save_profile()
            except OSError as e:
                st.error(f'Unable to save profile: {e}')
            else:
                reset()
                go(3)

# ===== 第三頁：一鍵多圖拍照分析 ＋ 多樣菜中英文手動輸入 =====
elif S.page == 3:
    st.header('📷 Capture Your Meal')
    st.write(f'Welcome, **{S.name}**! Choose how to enter your meal, then tap **Analyze My Meal**.')

    method = st.radio(
        'Input method',
        ['Upload Photos (Multiple Allowed)', 'Take Photos (Multiple Allowed)', 'Manual Entry (Multiple Dishes)'],
        horizontal=True,
    )

    if method != 'Upload Photos (Multiple Allowed)':
        _stash_live_uploads()

    if method == 'Manual Entry (Multiple Dishes)':
        st.caption('Enter each dish in any language (e.g., "White rice", "Grilled chicken", "Braised pork").')
        for idx, item in enumerate(S.manual_items):
            uid = item['id']
            col_m1, col_m2, col_m3, col_m4 = st.columns([2.6, 1.15, 1.65, 0.6])
            item['name'] = col_m1.text_input(f'Dish {idx + 1} (Any Language)', value=item['name'], key=f'man_name_{uid}')
            item['grams'] = col_m2.number_input('Grams (g)', min_value=1.0, max_value=5000.0, value=float(item['grams']), step=10.0, format='%.1f', key=f'man_g_{uid}')
            cook_idx = COOKING_METHODS.index(item['cooking']) if item['cooking'] in COOKING_METHODS else 0
            item['cooking'] = col_m3.selectbox('Cooking', options=list(COOKING_METHODS), index=cook_idx, key=f'man_cook_{uid}')
            with col_m4:
                st.write('')
                if len(S.manual_items) > 1 and st.button('🗑️', key=f'man_del_{uid}', help='Remove dish'):
                    removed = S.manual_items.pop(idx)
                    r_uid = removed['id']
                    for pref in ('man_name_', 'man_g_', 'man_cook_'):
                        S.pop(f'{pref}{r_uid}', None)
                    st.rerun()

        if st.button('➕ Add Another Dish'):
            S.manual_seq = int(S.get('manual_seq', len(S.manual_items))) + 1
            S.manual_items.append({'id': S.manual_seq, 'name': '', 'grams': 100.0, 'cooking': ''})
            st.rerun()

        _, _, col_next = st.columns([1, 1.2, 1.8])
        if col_next.button('🔍 Analyze My Meal →', type='primary', use_container_width=True):
            try:
                with st.spinner('🥗 Analyzing your meal nutrition and safety...'):
                    built_rows = []
                    for item in S.manual_items:
                        raw_name = item['name'].strip()
                        if not raw_name:
                            continue
                        built_rows.append({
                            'name': raw_name,
                            'grams': item['grams'],
                            'cooking': item['cooking'],
                            'weight_source': 'user_entered',
                        })
                    if not built_rows:
                        st.warning('Please enter at least one dish name.')
                    else:
                        S.photos = []
                        S.skipped_photo_warnings = []
                        S.foods = built_rows
                        run_nutrition_and_safety(S.foods, source='manual')
                        if S.result and S.result.get('non_food_items'):
                            bad = ', '.join(S.result['non_food_items'])
                            S.result = None
                            st.error(f'⚠️ Non-food item(s) detected: {bad} — Please enter real food or dish names.')
                        else:
                            go(4)
            except Exception as exc:
                st.error(f'Manual analysis failed: {exc}')
    else:
        left, right = st.columns([1.4, 1], gap='large')
        display_entries = []
        with right:
            if method == 'Take Photos (Multiple Allowed)':
                cam_photo = st.camera_input('Take a photo', key=f'camera_{S.version}')
                if cam_photo is not None:
                    cam_bytes = cam_photo.getvalue()
                    if not S.cam_photos or S.cam_photos[-1] != cam_bytes:
                        S.cam_photos.append(cam_bytes)
                        S.result = None
                        S.audio = None
                if S.cam_photos:
                    if st.button('➕ Take Another Photo', use_container_width=True):
                        S.version += 1
                        st.rerun()
                display_entries = [{'bytes': b, 'removable': True, 'kind': 'cam', 'idx': i} for i, b in enumerate(S.cam_photos)]
            else:
                uploaded_files = st.file_uploader(
                    'Upload one or more meal photos',
                    type=['jpg', 'jpeg', 'png'],
                    accept_multiple_files=True,
                    key=f'upload_{S.version}',
                )
                live_bytes = [f.getvalue() for f in uploaded_files] if uploaded_files else []
                S.last_live_uploads = list(live_bytes)
                live_set = set(live_bytes)
                for p_idx, pb in enumerate(S.preserved_photos):
                    if pb not in live_set:
                        display_entries.append({'bytes': pb, 'removable': True, 'kind': 'preserved', 'idx': p_idx})
                for l_idx, lb in enumerate(live_bytes):
                    display_entries.append({'bytes': lb, 'removable': False, 'kind': 'live', 'idx': l_idx})
                if live_bytes:
                    st.caption('Tip: Click × next to any filename above to remove a newly uploaded photo.')
                elif S.preserved_photos:
                    st.caption('Previously uploaded photo(s) are preserved on the left. You can add more or click Remove.')

            active_photos = [e['bytes'] for e in display_entries]
            S.photos = list(active_photos)

            if st.button('🔄 Clear All Photos', use_container_width=True):
                reset()
                st.rerun()

        with left:
            st.subheader(f'Meal Preview ({len(active_photos)} photo{"s" if len(active_photos) != 1 else ""})')
            if display_entries:
                p_cols = st.columns(min(len(display_entries), 2))
                for idx, entry in enumerate(display_entries):
                    with p_cols[idx % len(p_cols)]:
                        try:
                            st.image(image_from_bytes(entry['bytes']), use_container_width=True)
                        except Exception:
                            st.error(f'Photo {idx + 1} is not a valid image file.')
                        if entry['removable']:
                            if st.button(f'🗑️ Remove Photo {idx + 1}', key=f"del_{entry['kind']}_{entry['idx']}_{idx}", use_container_width=True):
                                if entry['kind'] == 'cam':
                                    S.cam_photos.pop(entry['idx'])
                                elif entry['kind'] == 'preserved':
                                    S.preserved_photos.pop(entry['idx'])
                                S.result = None
                                S.audio = None
                                st.rerun()
            else:
                st.info('Your meal photo(s) will appear here.')

        _, _, col_next = st.columns([1, 1.2, 1.8])
        if col_next.button('🔍 Analyze My Meal →', type='primary', disabled=not active_photos, use_container_width=True):
            try:
                with st.spinner('🥗 Analyzing your meal photos, nutrition, and safety...'):
                    all_foods = []
                    valid_photos = []
                    no_food_msgs = []
                    review_msgs = []
                    service_err_msgs = []
                    for idx, raw_bytes in enumerate(active_photos, start=1):
                        rec = _recognize_with_retry(raw_bytes)
                        status = rec.get('status')
                        raw_msg = str(rec.get('message') or '').strip()
                        if rec.get('dishes'):
                            valid_photos.append(raw_bytes)
                            for d in rec['dishes']:
                                all_foods.append({
                                    'name': d.get('name', ''),
                                    'name_zh': d.get('name_zh') or '',
                                    'grams': float(d.get('estimated_grams') or 100.0),
                                    'cooking': str(d.get('cooking_method') or d.get('cooking') or '').strip(),
                                    'weight_source': 'ai_estimate',
                                })
                        elif status == 'error':
                            service_err_msgs.append(f"Photo {idx}: Recognition service temporarily unavailable.")
                        elif status == 'no_food':
                            no_food_msgs.append(f"Photo {idx}: No food was detected.")
                        else:
                            review_msgs.append(f"Photo {idx}: Could not clearly identify all items — please retake a clearer photo or use Manual Entry.")
                    if not all_foods:
                        if service_err_msgs and not no_food_msgs and not review_msgs:
                            st.error('⚠️ Recognition service temporarily unavailable: ' + ' | '.join(service_err_msgs) + ' Please try again shortly or switch to Manual Entry.')
                        elif no_food_msgs and not service_err_msgs and not review_msgs:
                            st.error('⚠️ No food detected! ' + ' | '.join(no_food_msgs) + ' Please upload a meal photo or switch to Manual Entry.')
                        else:
                            combined = service_err_msgs + review_msgs + no_food_msgs
                            st.error('⚠️ Unable to recognize meal photos — ' + ' | '.join(combined))
                    else:
                        skipped = service_err_msgs + review_msgs + no_food_msgs
                        S.skipped_photo_warnings = skipped
                        S.photos = valid_photos
                        S.foods = all_foods
                        run_nutrition_and_safety(S.foods, source='ai_confirmed')
                        go(4)
            except Exception as exc:
                st.error(f'Analysis failed: {exc}')

# ===== 第四頁：完整分析結果 =====
elif S.page == 4:
    if not S.result:
        go(3)
    r = S.result
    st.header('📋 Full Nutrition & Safety Analysis')
    st.markdown(f"### Overall Status: <span style='color:{r['status_color']}'>{r['overall_status']}</span>", unsafe_allow_html=True)
    st.caption(f"Engine: `{r.get('engine_used', 'Unknown')}`")

    for err in r.get('errors', []):
        st.error(f'⚠️ System Notice: {err}')

    if S.get('skipped_photo_warnings'):
        st.warning('Skipped photo(s): ' + ' | '.join(S.skipped_photo_warnings))

    if S.meal_data and S.meal_data.get('not_found'):
        en_map = {}
        for d in S.meal_data.get('dishes', []):
            if d.get('name') and d.get('display_name'):
                en_map[d['name']] = d['display_name']
        for f in S.foods:
            if f.get('name_zh') and f.get('name'):
                en_map[f['name_zh']] = f['name']
        unmatched_labels = [en_map.get(x, x) for x in S.meal_data['not_found']]
        st.warning(f"Items not matched in local database: {', '.join(unmatched_labels)} (evaluated via AI when available).")

    left, middle, right = st.columns([1, 1.2, 1.15], gap='large')

    with left:
        st.subheader('Meal Photo & Profile')
        if S.photos:
            for raw_bytes in S.photos:
                st.image(image_from_bytes(raw_bytes), use_container_width=True)
        if S.foods:
            st.markdown('**Detected Items:** ' + ', '.join(f"{f['name']} ({f['grams']:.0f}g)" for f in S.foods))
        st.write(f"**{S.name}** | {S.age} yrs | {S.height:.1f} cm | {S.weight:.1f} kg")
        if r.get('bmi') is not None:
            st.markdown(f"<div class='bmi-box'>BMI: {r['bmi']} ({r['bmi_category']})</div>", unsafe_allow_html=True)
            st.write(r['bmi_advice'])
        display_conditions = [c for c in S.conditions if c != 'None']
        if S.other_condition:
            display_conditions.append(S.other_condition)
        display_allergies = [a for a in S.allergies if a != 'None']
        if S.other_allergy:
            display_allergies.append(S.other_allergy)
        st.write('**Conditions:** ' + (', '.join(display_conditions) or 'None'))
        st.write('**Allergies:** ' + (', '.join(display_allergies) or 'None'))

    with middle:
        st.subheader('Nutrition Summary & Daily Share')
        daily = r.get('daily_recommended_intake', {})
        share = r.get('meal_share_of_daily', {})
        if r.get('is_nutrition_estimated'):
            est_note = ' (AI Est.)'
        elif r.get('is_partial_nutrition'):
            est_note = ' (Partial DB)'
        else:
            est_note = ''

        metrics = [
            (f'Calories{est_note}', 'total_calories', 'kcal', f"{share.get('calories_pct')}% of {daily.get('daily_calories_kcal')} kcal/day" if share.get('calories_pct') is not None else f"Target: {daily.get('daily_calories_kcal')} kcal/day"),
            (f'Sodium{est_note}', 'total_sodium', 'mg', f"{share.get('sodium_pct')}% of {daily.get('daily_sodium_limit_mg')} mg/day limit" if share.get('sodium_pct') is not None else f"Limit: < {daily.get('daily_sodium_limit_mg')} mg/day"),
            (f'Protein{est_note}', 'total_protein', 'g', f"Daily target: {daily.get('daily_protein_g')} g/day"),
            (f'Sugar{est_note}', 'total_sugar', 'g', f"Limit: < {daily.get('daily_added_sugar_limit_g')} g/day"),
            (f'Potassium{est_note}', 'total_potassium', 'mg', f"Daily ref: {daily.get('daily_potassium_mg')} mg/day"),
        ]
        cards_html = ["<div class='metric-grid'>"]
        for label, key, unit, sub_txt in metrics:
            v = r.get(key)
            val_str = 'N/A' if v is None else f'{v} {unit}'
            cards_html.append(
                f"<div class='metric-card'>"
                f"<div class='metric-card-label'>{label}</div>"
                f"<div class='metric-card-val'>{val_str}</div>"
                f"<div class='metric-card-sub'>{sub_txt}</div>"
                f"</div>"
            )
        cards_html.append("</div>")
        st.markdown("".join(cards_html), unsafe_allow_html=True)

        if r.get('food_group_assessments'):
            st.divider()
            st.subheader('🥗 Six Food Groups Balance')
            fg_colors = {'too_little': '#2B6CB0', 'balanced': '#2E6F4E', 'too_much': '#C53030'}
            for fg in r['food_group_assessments']:
                col_hex = fg_colors.get(fg['status'], '#4A3F35')
                unit_lbl = fg.get('unit') or ('cup' if fg['group'] == 'Dairy' else 'svg')
                st.markdown(
                    f"<div class='dish-card' style='border-left-color:{col_hex};'>"
                    f"<b>{fg['group']}</b>: <span style='color:{col_hex};font-weight:700;'>{fg['status'].replace('_', ' ').title()}</span> "
                    f"({fg['estimated_servings']} {unit_lbl} / Target {fg['recommended_per_meal']})<br>"
                    f"<small>{fg['note']}</small></div>",
                    unsafe_allow_html=True,
                )

    with right:
        st.subheader('🚦 Alerts & Personalized Advice')
        for a in r.get('alerts', []):
            st.error(f'🔴 {a}')
        for c in r.get('cautions', []):
            st.warning(f'🟡 {c}')
        for p in r.get('praises', []):
            st.success(f'🟢 {p}')
        if r.get('sarcopenia_note'):
            st.info(f"💪 **Sarcopenia Prevention**: {r['sarcopenia_note']}")

        if r.get('dish_assessments'):
            st.markdown('**Per-Dish Breakdown**')
            for d in r['dish_assessments']:
                icon = {'red': '🔴', 'yellow': '🟡', 'green': '🟢'}.get(d['level'], '⚪')
                st.write(f"{icon} **{d['name']}** — {d['reason']}")

        st.divider()
        st.subheader('🔊 Spoken Dietary Advice')
        st.info(f"📢 \"{r.get('speech_text', '')}\"")
        if st.button('🔊 Listen to Advice', use_container_width=True):
            with st.spinner('Synthesizing voice...'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    mp3_path = get_advisor(S.use_ai).generate_voice(r['speech_text'], str(Path(tmpdir) / 'advice.mp3'))
                    S.audio = Path(mp3_path).read_bytes()
        if S.audio:
            st.audio(S.audio, format='audio/mp3', autoplay=True)

    _, _, col_next = st.columns([1, 1.2, 1.8])
    if col_next.button('Scan Another Meal', type='primary', use_container_width=True):
        reset()
        go(3)
