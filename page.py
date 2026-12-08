# ===== 1. 匯入套件與組員模組 =====
# Streamlit 負責網頁介面；Pillow 負責圖片讀取、旋轉及繪圖。
import streamlit as st
from PIL import Image, ImageOps, ImageDraw
# BytesIO 將上傳的二進位資料轉成可讀取的圖片；Path 管理檔案路徑。
from io import BytesIO
from pathlib import Path
# tempfile、json、os 用於暫存語音及安全替換本機設定檔。
import tempfile
import json
import os
# ===== 串接位置 ①：匯入 B、C、D 組員模組 =====
# B：食物辨識與圖片前處理（待完整 member_b 資料夾到位）
# from member_b.preprocessing import prepare_image
# from member_b.recognition import FoodRecognizer
# C：營養計算（待確認正式檔名及函式名稱）
# D：飲食分析與語音
# from dietary_advisor import DietaryAdvisor
# 目前全部保持註解，避免缺少模組時網頁無法啟動。

# ===== 2. 網頁外觀 =====
# wide 讓桌面網頁採橫式配置；下方 CSS 統一背景、字體及按鈕樣式。
st.set_page_config(page_title='AI Nutrition Assistant', page_icon='🥗', layout='wide')
st.markdown('''<style>
.stApp {background:#FFFDF7;color:#26382E;}
.block-container {max-width:1500px;padding-top:2rem;}
h1,h2,h3 {color:#285943!important;}
p,label {font-size:18px!important;}
.stButton button,.stFormSubmitButton button {background:#388E65;color:white;border-radius:12px;min-height:48px;}
</style>''', unsafe_allow_html=True)

# 中英文對照：疾病及使用者指定的十一類過敏原
DISEASES = {'Hypertension':'高血壓','Gout':'痛風','Chronic Kidney Disease (CKD)':'慢性腎臟病','Diabetes':'糖尿病','Hyperlipidemia':'高血脂','Fatty Liver':'脂肪肝','GERD':'胃食道逆流','Lactose Intolerance':'乳糖不耐症','Celiac Disease':'乳糜瀉'}
ALLERGIES = {'🦐 Crustaceans':'甲殼類及其製品','🥭 Mango':'芒果及其製品','🥜 Peanuts':'花生及其製品','🥛 Cow & Goat Milk':'牛奶、羊奶及其製品','🥚 Eggs':'蛋及其製品','🌰 Tree Nuts':'堅果類及其製品','🌱 Sesame':'芝麻及其製品','🌾 Gluten-containing Cereals':'含麩質之穀物及其製品','🫘 Soybeans':'大豆及其製品','🐟 Fish':'魚類及其製品','🧪 Sulfites':'亞硫酸鹽類'}
# 保存過敏原標示例外及門檻，供 D 模組參考，並非安全判定規則。
ALLERGY_SCOPE = '標示分類例外：牛羊奶來源乳糖醇；穀類來源葡萄糖漿、麥芽糊精及酒類；大豆高度提煉或純化油脂、混合形式生育醇及衍生物、植物固醇及其酯；魚明膠用作維生素或類胡蘿蔔素載體或酒類澄清用途。亞硫酸鹽標示門檻為終產品二氧化硫殘留每公斤10毫克以上。標示例外不代表個人食用安全。'
# 將 B 模組回傳的英文菜名轉成 D 模組較容易處理的中文名稱。
FOODS = {'rice':'白飯','chicken':'雞肉','broccoli':'花椰菜','banana':'香蕉','cake':'蛋糕','instant noodles':'泡麵','sausage':'香腸'}
# B 尚未完成正式辨識：不可將模擬座標當作真實位置
DEMO = True
# 單人本機版：健康資料保存在使用者家目錄，不上傳 GitHub
PROFILE_PATH = Path.home() / '.careplate' / 'preview_profile.json'
# 只永久保存個人設定，不保存照片、分析結果或語音。
PROFILE_KEYS = ('name','age','height','weight','conditions','other_condition','allergies','other_allergy','use_ai')
# ===== 3. 初始化與讀取個人檔案 =====
# Session State 在 Streamlit 重跑程式時保留目前頁面及操作資料。
S = st.session_state
# 第一次使用才建立預設值；已有資料不覆蓋。
for k,v in dict(page=1,name='',age=65,height=160.,weight=60.,conditions=[],other_condition='',allergies=[],other_allergy='',use_ai=False,photo=None,version=0,foods=[],result=None,audio=None).items():
    if k not in S: S[k]=v

# 每次開啟新的 Streamlit session，只讀取一次已儲存的檔案
if 'profile_loaded' not in S:
    S.profile_loaded = True
    try:
        saved = json.loads(PROFILE_PATH.read_text(encoding='utf-8'))
        # 檢查設定欄位是否齊全；若已完成設定，直接進入第三頁。
        if saved.get('name') and all(k in saved for k in PROFILE_KEYS):
            for k in PROFILE_KEYS: S[k] = saved[k]
            S.page = 3
    # 找不到設定檔代表首次使用，維持第一頁。
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError):
        st.warning('Saved profile could not be read. Please set up your profile again.')

# 相容舊版已儲存的疾病名稱。
old_labels = {'High Blood Pressure':'Hypertension','High Cholesterol':'Hyperlipidemia','Chronic Kidney Disease':'Chronic Kidney Disease (CKD)'}
S.conditions = [old_labels.get(x, x) for x in S.conditions]

# ===== 4. 共用函式 =====
# 將個人健康設定寫入本機 JSON，關閉網頁後仍可讀取。
def save_profile():
    PROFILE_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # 先寫入暫存檔，再原子替換，避免寫入中斷造成資料損毀
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=PROFILE_PATH.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump({k:S[k] for k in PROFILE_KEYS}, f, ensure_ascii=False, indent=2)
        except Exception:
            f.close(); temp.unlink(missing_ok=True); raise
    try:
        os.replace(temp, PROFILE_PATH)
    finally:
        temp.unlink(missing_ok=True)

# 更新頁碼並要求 Streamlit 重新執行，顯示指定頁面。
def go(n):
    S.page=n
    st.rerun()

# 清除上一餐的資料，不清除個人健康設定；版本號更新拍照元件。
def reset():
    S.photo=None; S.result=None; S.foods=[]; S.audio=None; S.version+=1

# 讀取照片並依 EXIF 修正方向，再轉成 RGB 格式。
def image_from_photo():
    return ImageOps.exif_transpose(Image.open(BytesIO(S.photo))).convert('RGB')

# 通用複選函式：將選項分散到指定欄數，並回傳勾選清單。
def choices(options, saved, prefix, columns):
    selected=[]
    cols=st.columns(columns)
    for i, option in enumerate(options):
        with cols[i%columns]:
            if st.checkbox(option,value=option in saved,key=f'{prefix}_{i}'):
                selected.append(option)
    return selected

# 至少選一項或填寫其他；None 不可與其他項目同時選擇。
def valid(selected, other):
    return bool(selected or other.strip()) and not ('None' in selected and (len(selected)>1 or other.strip()))

# 通用上一頁／下一頁按鈕函式（目前各頁另有自己的按鈕）。
def nav(back, next_page=None, next_label='Next →'):
    a,b,c=st.columns([1,2,1])
    if a.button('← Back',use_container_width=True): go(back)
    if next_page is not None and c.button(next_label,use_container_width=True): go(next_page)

# ===== 5. 共用標題與五頁進度列 =====
st.title('🥗 Nutrition Assistant')
st.write('Eat smarter, live healthier.')
if DEMO: st.caption('UI preview — analysis and voice are not connected.')
for i,c in enumerate(st.columns(5),1):
    label=['Profile','Allergies','Photo','Results','Analysis'][i-1]
    bg='#388E65' if S.page==i else '#E7EDE5'
    fg='white' if S.page==i else '#285943'
    c.markdown(f'<div style="background:{bg};color:{fg};padding:12px;text-align:center;border-radius:10px">{i}. {label}</div>',unsafe_allow_html=True)
st.divider()

# 第一頁：個人資料與疾病
if S.page==1:
    with st.form('profile'):
        left,right=st.columns([1,1.2],gap='large')
        with left:
            st.header('👤 Personal Information')
            name=st.text_input('Full Name',S.name)
            age=st.number_input('Age',1,120,S.age)
            a,b=st.columns(2)
            height=a.number_input('Height (cm)',30.,250.,S.height)
            weight=b.number_input('Weight (kg)',2.,300.,S.weight)
        with right:
            st.header('❤️ Health Conditions')
            conditions=choices(['None',*DISEASES],S.conditions,'disease',2)
            other=st.text_input('Other Health Conditions',S.other_condition)
        submitted=st.form_submit_button('Next: Food Allergies →')
    if submitted:
        if not name.strip() or not valid(conditions,other):
            st.warning('Enter your name and select conditions or None (not both).')
        else:
            S.name=name.strip(); S.age=age; S.height=height; S.weight=weight
            S.conditions=conditions; S.other_condition=other.strip(); S.result=None; S.audio=None
            go(2)

# 第二頁：十一類過敏原，橫式三欄
elif S.page==2:
    st.header('⚠️ Food Allergies')
    st.write('Select all that apply.')
    with st.form('allergy_profile'):
        none=st.checkbox('No Known Food Allergies / 無已知食物過敏',value='None' in S.allergies)
        selected=[]
        cols=st.columns(3,gap='medium')
        for i,(label,zh) in enumerate(ALLERGIES.items()):
            with cols[i%3]:
                with st.container(border=True):
                    if st.checkbox(label,value=label in S.allergies,key=f'allergy_{i}'):
                        selected.append(label)
                    st.caption(zh)
        other=st.text_input('Other Allergies / 其他過敏原',S.other_allergy)
        if none: selected.append('None')
        st.caption('A photo cannot confirm ingredients, sulfite levels or cross-contact.')
        st.caption('Your health profile is saved locally on this computer for future meals. Use only on a private computer.')
        use_ai=st.checkbox('Enable Gemini AI analysis',value=False,disabled=True)
        st.caption('AI integration is not connected. No data is sent to Gemini.')
        a,b,c=st.columns([1,2,1])
        back=a.form_submit_button('← Back')
        submitted=c.form_submit_button('Next: Take a Photo →')
    if back:
        S.allergies=selected; S.other_allergy=other; S.use_ai=use_ai; go(1)
    if submitted:
        if not valid(selected,other): st.warning('Select allergies or No Known Food Allergies (not both).')
        else:
            S.allergies=selected; S.other_allergy=other.strip(); S.use_ai=use_ai
            try:
                save_profile()
            except OSError as e:
                st.error(f'Unable to save profile: {e}')
            else:
                reset(); go(3)

# 第三頁：拍照與上傳
elif S.page==3:
    st.header('📷 Capture Your Meal')
    st.write(f'Welcome, {S.name}!')
    st.caption('Your saved health profile will be used for this meal.')
    left,right=st.columns([1.5,1],gap='large')
    with right:
        method=st.radio('Input method',['Take a Photo','Upload a Photo'],horizontal=True)
        if method=='Take a Photo': photo=st.camera_input('Take a photo',key=f'camera_{S.version}')
        else: photo=st.file_uploader('Upload a photo',type=['jpg','jpeg','png'],key=f'upload_{S.version}')
        if photo is not None and photo.getvalue()!=S.photo:
            S.photo=photo.getvalue(); S.result=None; S.audio=None
        if st.button('Retake / Change Photo'):
            reset(); st.rerun()
    with left:
        st.subheader('Meal Preview')
        if S.photo:
            try: st.image(image_from_photo(),use_container_width=True)
            except Exception: st.error('Invalid image.')
        else: st.info('Your meal photo will appear here.')
    a,b,c=st.columns([1,2,1])
    if a.button('Edit Profile'): go(1)
    if c.button('Analyze My Meal →',disabled=not S.photo):
        # ===== 串接位置 ②：按下 Analyze My Meal 後執行 =====
        # B：將 S.photo 傳入圖片前處理及辨識，取得食物名稱、份量及可用座標。
        #     將辨識結果存入 S.foods；若 B 要求確認份量，須先完成確認。
        # C：接收 B 的食物資料，計算營養成分；正式輸入輸出格式待確認。
        # D：接收食物、營養資料及個人設定（S.conditions、S.allergies、
        #     S.other_condition、S.other_allergy、S.age、S.height、S.weight）。
        #     將正式分析結果存入 S.result，再呼叫 go(4)。
        # 目前僅驗證圖片並切換頁面，不執行 AI 分析。
        try:
            image_from_photo()
            S.result = {'preview': True}
            go(4)
        except Exception:
            st.error('Invalid image.')

# 第四頁：簡單結果與語音
elif S.page==4:
    if not S.result or not S.photo: go(3)
    st.header('Your Meal Results')
    left,right=st.columns([1.6,1],gap='large')
    with left:
        # ===== 串接位置 ③：B 的座標 + D 的警示 =====
        # 待確認座標與照片尺寸一致，並正確配對食物後，再繪製紅圈。
        st.image(image_from_photo(),use_container_width=True)
        st.caption('Food annotations will appear here after integration.')
    with right:
        st.subheader('💡 Dietary Reminder')
        # D：從 S.result 取得飲食警示，顯示於此。
        st.info('Dietary reminders will appear here.')
        # D：接入語音生成函式後啟用按鈕，使用 st.audio 播放。
        st.button('🔊 Listen to Advice',use_container_width=True,disabled=True)
        if st.button('View Full Analysis →',use_container_width=True): go(5)
    a,b,c=st.columns([1,2,1])
    if a.button('← Back'): go(3)
    if c.button('Scan Another Meal'): reset(); go(3)

# 第五頁：完整營養與飲食分析
elif S.page==5:
    if not S.result: go(3)
    # ===== 串接位置 ④：顯示 C 的營養數據及 D 的完整分析 =====
    # 正式串接後依回傳格式調整欄位；目前維持空白預覽。
    r=S.result
    st.header('📋 Full Nutrition Analysis')
    st.caption('UI preview — no analysis has been performed.')
    left,right=st.columns([1,1.2],gap='large')
    with left:
        st.subheader('Personal Profile')
        st.write(f'{S.name} | {S.age} years | {S.height} cm | {S.weight} kg')
        st.write('Health Conditions: '+', '.join(S.conditions+[S.other_condition] if S.other_condition else S.conditions))
        st.write('Food Allergies: '+', '.join(S.allergies+[S.other_allergy] if S.other_allergy else S.allergies))
        st.subheader('Nutrition Summary')
        cols=st.columns(2)
        for i,(label,key,unit) in enumerate([('Calories','total_calories','kcal'),('Sodium','total_sodium','mg'),('Protein','total_protein','g'),('Sugar','total_sugar','g'),('Potassium','total_potassium','mg')]):
            v=r.get(key)
            if key in ('total_calories','total_sodium') and not r.get('is_nutrition_estimated'): v=None
            cols[i%2].metric(label,'N/A' if v is None else f'{v} {unit}')
        st.caption('Nutrition data will appear after integration.')
        st.subheader('Muscle Health'); st.write('—')
    with right:
        st.subheader('Food Assessment')
        st.info('Food assessment will appear here.')
        st.subheader('Important Warnings')
        st.write('—')
        st.subheader('Dietary Cautions')
        st.write('—')
        st.subheader('Positive Suggestions')
        st.write('—')
    a,b,c=st.columns([1,2,1])
    if a.button('← Back to Results'): go(4)
    if c.button('Scan Another Meal'): reset(); go(3)
