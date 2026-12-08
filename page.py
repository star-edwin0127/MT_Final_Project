import streamlit as st
from PIL import Image, ImageOps, ImageDraw
from io import BytesIO
from pathlib import Path
import tempfile
import json
import os
from food_recognition import preprocessing
from dietary_advisor import DietaryAdvisor

st.set_page_config(page_title='AI Nutrition Assistant', page_icon='🥗', layout='wide')
st.markdown('''<style>
.stApp {background:#FFFDF7;color:#26382E;}
.block-container {max-width:1500px;padding-top:2rem;}
h1,h2,h3 {color:#285943!important;}
p,label {font-size:18px!important;}
.stButton button,.stFormSubmitButton button {background:#388E65;color:white;border-radius:12px;min-height:48px;}
</style>''', unsafe_allow_html=True)

# 中英文對照：疾病及使用者指定的十一類過敏原
DISEASES = {'Diabetes':'糖尿病','High Blood Pressure':'高血壓','Gout':'痛風','High Cholesterol':'高血脂','Chronic Kidney Disease':'慢性腎臟病','Fatty Liver':'脂肪肝','GERD':'胃食道逆流','Lactose Intolerance':'乳糖不耐症','Celiac Disease':'乳糜瀉'}
ALLERGIES = {'🦐 Crustaceans':'甲殼類及其製品','🥭 Mango':'芒果及其製品','🥜 Peanuts':'花生及其製品','🥛 Cow & Goat Milk':'牛奶、羊奶及其製品','🥚 Eggs':'蛋及其製品','🌰 Tree Nuts':'堅果類及其製品','🌱 Sesame':'芝麻及其製品','🌾 Gluten-containing Cereals':'含麩質之穀物及其製品','🫘 Soybeans':'大豆及其製品','🐟 Fish':'魚類及其製品','🧪 Sulfites':'亞硫酸鹽類'}
ALLERGY_SCOPE = '標示分類例外：牛羊奶來源乳糖醇；穀類來源葡萄糖漿、麥芽糊精及酒類；大豆高度提煉或純化油脂、混合形式生育醇及衍生物、植物固醇及其酯；魚明膠用作維生素或類胡蘿蔔素載體或酒類澄清用途。亞硫酸鹽標示門檻為終產品二氧化硫殘留每公斤10毫克以上。標示例外不代表個人食用安全。'
FOODS = {'rice':'白飯','chicken':'雞肉','broccoli':'花椰菜','banana':'香蕉','cake':'蛋糕','instant noodles':'泡麵','sausage':'香腸'}
# B 尚未完成正式辨識：不可將模擬座標當作真實位置
DEMO = True
# 單人本機版：健康資料保存在使用者家目錄，不上傳 GitHub
PROFILE_PATH = Path.home() / '.careplate' / 'profile.json'
PROFILE_KEYS = ('name','age','height','weight','conditions','other_condition','allergies','other_allergy','use_ai')
S = st.session_state
for k,v in dict(page=1,name='',age=65,height=160.,weight=60.,conditions=[],other_condition='',allergies=[],other_allergy='',use_ai=False,photo=None,version=0,foods=[],result=None,audio=None).items():
    if k not in S: S[k]=v

# 每次開啟新的 Streamlit session，只讀取一次已儲存的檔案
if 'profile_loaded' not in S:
    S.profile_loaded = True
    try:
        saved = json.loads(PROFILE_PATH.read_text(encoding='utf-8'))
        if saved.get('name') and all(k in saved for k in PROFILE_KEYS):
            for k in PROFILE_KEYS: S[k] = saved[k]
            S.page = 3
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError):
        st.warning('Saved profile could not be read. Please set up your profile again.')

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

def go(n):
    S.page=n
    st.rerun()

def reset():
    S.photo=None; S.result=None; S.foods=[]; S.audio=None; S.version+=1

def image_from_photo():
    return ImageOps.exif_transpose(Image.open(BytesIO(S.photo))).convert('RGB')

@st.cache_resource
def advisor(use_ai):
    return DietaryAdvisor(use_ai=use_ai,speech_rate='-15%')

def choices(options, saved, prefix, columns):
    selected=[]
    cols=st.columns(columns)
    for i, option in enumerate(options):
        with cols[i%columns]:
            if st.checkbox(option,value=option in saved,key=f'{prefix}_{i}'):
                selected.append(option)
    return selected

def valid(selected, other):
    return bool(selected or other.strip()) and not ('None' in selected and (len(selected)>1 or other.strip()))

def nav(back, next_page=None, next_label='Next →'):
    a,b,c=st.columns([1,2,1])
    if a.button('← Back',use_container_width=True): go(back)
    if next_page is not None and c.button(next_label,use_container_width=True): go(next_page)

st.title('🥗 AI Nutrition Assistant')
st.write('Eat smarter, live healthier.')
if DEMO: st.caption('Prototype — food recognition is simulated. Not a real meal assessment.')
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
        use_ai=st.checkbox('Enable Gemini AI analysis',value=S.use_ai)
        st.caption('If enabled, health information, allergies and food names are sent to Gemini. Your real name is not included. Local rules are limited.')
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
        try:
            with st.spinner('Analyzing your meal...'):
                S.foods=recognize_food(image_from_photo())['foods']
                conditions=[DISEASES[x] for x in S.conditions if x in DISEASES]
                if S.other_condition: conditions.append(S.other_condition)
                allergies=[ALLERGIES[x] for x in S.allergies if x in ALLERGIES]
                if S.other_allergy: allergies.append(S.other_allergy)
                notes=f'年齡：{S.age}；身高：{S.height}cm；體重：{S.weight}kg；過敏原：'+('、'.join(allergies) or '無已知')+'。'+ALLERGY_SCOPE+' 不可僅憑菜名確認過敏安全。'
                profile={'name':'長輩','conditions':conditions,'notes':notes}
                dishes=[{'name':FOODS.get(f['name'].lower(),f['name'])} for f in S.foods]
                S.result=advisor(S.use_ai).evaluate_meal(profile,{'dishes':dishes})
                S.audio=None
            go(4)
        except Exception as e: st.error(f'Analysis failed: {e}')

# 第四頁：簡單結果與語音
elif S.page==4:
    if not S.result or not S.photo: go(3)
    st.header('Your Meal Results')
    left,right=st.columns([1.6,1],gap='large')
    assessments=S.result.get('dish_assessments',[])
    with left:
        image=image_from_photo()
        if DEMO:
            # 示範座標只畫在獨立示意圖，不畫在真實上傳照片上
            st.image(image,use_container_width=True)
            st.warning('Uploaded photo — not analyzed by a real detector.')
            demo=Image.new('RGB',(640,420),'#EAF1E8')
            draw=ImageDraw.Draw(demo)
            for i,f in enumerate(S.foods[:4]):
                x=30+(i%2)*310; y=25+(i//2)*200
                name=FOODS.get(f['name'].lower(),f['name'])
                flagged=any(d['name'] in (name,f['name']) and d['level'] in ('red','yellow') for d in assessments)
                draw.rounded_rectangle((x,y,x+270,y+170),radius=20,fill='white')
                draw.text((x+30,y+75),f['name'],fill='black')
                if flagged: draw.ellipse((x+5,y+5,x+265,y+165),outline='red',width=5)
            st.image(demo,caption='Simulated warning layout — not actual food locations',use_container_width=True)
        else:
            # 正式 B 模組接入後，需驗證座標及食物 ID 配對
            st.image(image,use_container_width=True)
    with right:
        st.subheader('💡 Dietary Reminder')
        flagged=[d for d in assessments if d['level'] in ('red','yellow')]
        for d in flagged:
            st.error(f"{d['name']} — {'Avoid / Check' if d['level']=='red' else 'Eat Less / Caution'}")
        if not flagged: st.info('No specific warning identified by the prototype; safety is not confirmed.')
        if S.result.get('alerts') or S.result.get('cautions'): st.warning('See full analysis for meal-level warnings.')
        if S.other_allergy or any(a!='None' for a in S.allergies):
            st.warning('Allergy safety cannot be confirmed. Check ingredients and cross-contact.')
        st.caption('Voice generation uses an online speech service.')
        if st.button('🔊 Listen to Advice',use_container_width=True):
            try:
                with tempfile.TemporaryDirectory() as folder:
                    text='以下為示範，並非實際照片分析。'+S.result.get('speech_text','')
                    path=advisor(S.use_ai).generate_voice(text,str(Path(folder)/'advice.mp3'),enable_eq=False)
                    S.audio=Path(path).read_bytes()
            except Exception: st.error('Voice generation failed. Check internet connection.')
        if S.audio: st.audio(S.audio,format='audio/mp3')
        if st.button('View Full Analysis →',use_container_width=True): go(5)
    a,b,c=st.columns([1,2,1])
    if a.button('← Back'): go(3)
    if c.button('Scan Another Meal'): reset(); go(3)

# 第五頁：完整營養與飲食分析
elif S.page==5:
    if not S.result: go(3)
    r=S.result
    st.header('📋 Full Nutrition Analysis')
    st.warning('Demo analysis. Food recognition and portions are not verified.')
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
        st.caption('AI estimates only; C nutrition database not connected. N/A = unavailable.')
        st.subheader('Muscle Health'); st.write(r.get('sarcopenia_note',''))
    with right:
        st.subheader('Food Assessment')
        for d in r.get('dish_assessments',[]):
            text=f"{d['name']}: {d['reason']}"
            if d['level']=='red': st.error(text)
            elif d['level']=='yellow': st.warning(text)
            else: st.info(text+' — Safety not confirmed.')
        for key,title,show in [('alerts','Important Warnings',st.error),('cautions','Dietary Cautions',st.warning),('praises','Positive Suggestions',st.info)]:
            if r.get(key):
                st.subheader(title)
                for item in r[key]: show(item)
        st.caption(r.get('engine_used',''))
        st.warning('Local rules do not fully assess allergies or all diseases. Verify ingredients independently.')
    a,b,c=st.columns([1,2,1])
    if a.button('← Back to Results'): go(4)
    if c.button('Scan Another Meal'): reset(); go(3)
