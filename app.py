import folium
from streamlit_folium import st_folium
from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter
import streamlit as st
import sqlite3
import base64
import json
import os
import uuid
from openai import OpenAI

# ---------------- CONFIGURATION ----------------

st.set_page_config(
    page_title="AI EcoStation",
    page_icon="♻️",
    layout="wide"
)
st.markdown("""
<style>
[data-testid="stAppViewContainer"] {
    background: #edf1e8 !important;
}

[data-testid="stMain"],
[data-testid="stHeader"] {
    background: transparent !important;
}

[data-testid="stMainBlockContainer"] {
    max-width: 1180px;
    padding-top: 2rem;
    padding-bottom: 3rem;
}

.stApp,
.stApp p,
.stApp label,
[data-testid="stMarkdownContainer"] {
    color: #293d32 !important;
}

h1, h2, h3 {
    color: #244c3b !important;
}

.eco-hero {
    position: relative;
    overflow: hidden;
    min-height: 320px;
    padding: 42px 48px 28px;
    margin: 12px 0 30px;
    border-left: 7px solid #cb795f;
    border-radius: 8px 42px 8px 42px;
    color: #fffdf7;
    background: linear-gradient(120deg, #315b49, #547965);
    box-shadow: 0 16px 38px rgba(39, 63, 48, .16);
}

.eco-hero::after {
    content: "01";
    position: absolute;
    right: 7%;
    top: 10px;
    color: rgba(239, 241, 216, .14);
    font-size: 190px;
    font-weight: 900;
    line-height: 1;
}

.eco-kicker,
.eco-title,
.eco-subtitle,
.eco-footer {
    position: relative;
    z-index: 1;
}

.eco-kicker {
    color: #f2c4a7;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 3px;
}

.eco-title {
    max-width: 720px;
    margin: 34px 0 14px;
    color: #fffdf7;
    font-size: clamp(38px, 6vw, 68px);
    font-weight: 800;
    line-height: 1;
    letter-spacing: -2px;
}

.eco-title span {
    color: #f2c4a7;
}

.eco-subtitle {
    max-width: 540px;
    color: #f1f3e9;
    font-size: 16px;
    line-height: 1.6;
}

.eco-footer {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    margin-top: 34px;
    padding-top: 14px;
    border-top: 1px solid rgba(255, 255, 255, .25);
    color: #e1e9dc;
    font-size: 11px;
    letter-spacing: 1px;
}

.stButton > button {
    border: 0;
    border-radius: 10px 22px 10px 22px;
    background: #cb795f;
    color: white;
    font-weight: 700;
}

.stButton > button:hover {
    background: #b9634a;
    color: white;
}

[data-testid="stMetric"] {
    padding: 18px;
    border: 1px solid #d6dfd2;
    border-radius: 10px 24px 10px 24px;
    background: #faf9f3;
    box-shadow: 0 6px 18px rgba(39, 63, 48, .07);
}

[data-testid="stAlert"] {
    border-radius: 12px;
}
</style>
""", unsafe_allow_html=True)
DB = "ecostation.db"

# ---------------- DATABASE ----------------

def connect_db():
    return sqlite3.connect(DB)

def setup_database():
    with connect_db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                points INTEGER DEFAULT 0
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS scans (
                id TEXT PRIMARY KEY,
                username TEXT,
                item TEXT,
                material TEXT,
                status TEXT DEFAULT 'Scanned'
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS coupons (
                code TEXT PRIMARY KEY,
                username TEXT,
                title TEXT,
                status TEXT DEFAULT 'Active'
            )
        """)

def register_user(username):
    with connect_db() as con:
        con.execute(
            "INSERT OR IGNORE INTO users(username) VALUES (?)",
            (username,)
        )

def get_points(username):
    with connect_db() as con:
        row = con.execute(
            "SELECT points FROM users WHERE username=?",
            (username,)
        ).fetchone()
    return row[0] if row else 0

def add_scan(username, item, material):
    scan_id = str(uuid.uuid4())
    with connect_db() as con:
        con.execute(
            "INSERT INTO scans(id, username, item, material) VALUES (?, ?, ?, ?)",
            (scan_id, username, item, material)
        )
    return scan_id

def confirm_scan(scan_id, username, points):
    with connect_db() as con:
        row = con.execute(
            "SELECT status FROM scans WHERE id=? AND username=?",
            (scan_id, username)
        ).fetchone()

        if row and row[0] == "Scanned":
            con.execute(
                "UPDATE scans SET status='Demo confirmed' WHERE id=?",
                (scan_id,)
            )
            con.execute(
                "UPDATE users SET points=points+? WHERE username=?",
                (points, username)
            )
            return True
    return False

def get_history(username):
    with connect_db() as con:
        return con.execute(
            """SELECT item, material, status
               FROM scans WHERE username=?
               ORDER BY rowid DESC LIMIT 20""",
            (username,)
        ).fetchall()

def create_coupon(username, title):
    code = "ECO-" + uuid.uuid4().hex[:8].upper()
    with connect_db() as con:
        con.execute(
            "INSERT INTO coupons(code, username, title) VALUES (?, ?, ?)",
            (code, username, title)
        )
    return code

def get_coupons(username):
    with connect_db() as con:
        return con.execute(
            """SELECT code, title, status
               FROM coupons WHERE username=?
               ORDER BY rowid DESC""",
            (username,)
        ).fetchall()

def redeem_coupon(username, cost, title):
    with connect_db() as con:
        row = con.execute(
            "SELECT points FROM users WHERE username=?",
            (username,)
        ).fetchone()

        if not row or row[0] < cost:
            return None

        con.execute(
            "UPDATE users SET points=points-? WHERE username=?",
            (cost, username)
        )

        code = "ECO-" + uuid.uuid4().hex[:8].upper()
        con.execute(
            "INSERT INTO coupons(code, username, title) VALUES (?, ?, ?)",
            (code, username, title)
        )
        return code

setup_database()

# ---------------- LANGUAGES ----------------

LANGUAGES = {
    "🇰🇿 Қазақша": "kk",
    "🇷🇺 Русский": "ru",
    "🇬🇧 English": "en"
}

WORDS = {
    "kk": {
        "subtitle": "Жасанды интеллект арқылы қалдықтарды тану",
        "name": "Пайдаланушы аты",
        "scan": "📸 Қоқысты камерамен сканерле",
        "upload": "Немесе суретті жүкте",
        "analyze": "🤖 AI арқылы талдау",
        "result": "AI талдау нәтижесі",
        "points": "Eco Points балансы",
        "advisor": "AI Eco Advisor кеңесі",
        "recycling": "Сұрыптау жолы",
        "impact": "Экологияға әсері",
        "material": "Материалы",
        "category": "Санаты",
        "confirm": "Демо: қалдық тапсырылғанын растау",
        "history": "Сканерлеу тарихы",
        "coupons": "Eco Coupon дүкені",
        "mycoupons": "Менің купондарым",
        "stats": "Статистика",
        "no_key": "OpenAI API кілті қосылмаған.",
        "error": "Талдау кезінде қате шықты.",
        "not_sure": "AI затты нақты анықтай алмады. Басқа сурет түсіріп көріңіз.",
        "welcome": "AI EcoStation сайтына қош келдіңіз!",
        "demo": "Демо режим: растау нақты қалдық қабылдау орнына қосылмаған.",
        "advisor": "AI кеңесі"
    },
    "ru": {
        "subtitle": "Распознавание отходов с помощью искусственного интеллекта",
        "name": "Имя пользователя",
        "scan": "📸 Сканировать отход камерой",
        "upload": "Или загрузить изображение",
        "analyze": "🤖 Анализировать с помощью AI",
        "result": "Результат AI-анализа",
        "points": "Баланс Eco Points",
        "advisor": "Совет AI Eco Advisor",
        "recycling": "Как сортировать",
        "impact": "Влияние на экологию",
        "material": "Материал",
        "category": "Категория",
        "confirm": "Демо: подтвердить сдачу отхода",
        "history": "История сканирований",
        "coupons": "Магазин Eco Coupon",
        "mycoupons": "Мои купоны",
        "stats": "Статистика",
        "no_key": "Ключ OpenAI API не подключен.",
        "error": "Ошибка во время анализа.",
        "not_sure": "AI не смог точно определить предмет. Попробуйте другое фото.",
        "welcome": "Добро пожаловать в AI EcoStation!",
        "demo": "Демо-режим: подтверждение пока не связано с реальным пунктом приёма.",
        "advisor": "Совет AI"
    },
    "en": {
        "subtitle": "AI-powered waste recognition",
        "name": "Username",
        "scan": "📸 Scan waste with camera",
        "upload": "Or upload an image",
        "analyze": "🤖 Analyze with AI",
        "result": "AI Analysis Result",
        "points": "Eco Points balance",
        "advisor": "AI Eco Advisor advice",
        "recycling": "How to sort",
        "impact": "Environmental impact",
        "material": "Material",
        "category": "Category",
        "confirm": "Demo: confirm waste delivery",
        "history": "Scan history",
        "coupons": "Eco Coupon Store",
        "mycoupons": "My coupons",
        "stats": "Statistics",
        "no_key": "OpenAI API key is not connected.",
        "error": "An error occurred during analysis.",
        "not_sure": "AI could not identify the item clearly. Try another photo.",
        "welcome": "Welcome to AI EcoStation!",
        "demo": "Demo mode: confirmation is not connected to a real recycling center.",
        "advisor": "AI Advice"
    }
}

# ---------------- HEADER ----------------

st.title("♻️ AI EcoStation")

language = st.selectbox(
    "🌐 Language / Тіл / Язык",
    list(LANGUAGES.keys())
)

lang = LANGUAGES[language]
t = WORDS[lang]

st.subheader(t["subtitle"])
st.write(t["welcome"])

username = st.text_input(t["name"], value="EcoUser")
username = username.strip()[:30] or "EcoUser"
register_user(username)

balance = get_points(username)

st.metric(t["points"], f"{balance} EP")
st.info(t["demo"])

# ---------------- AI API KEY ----------------

def get_api_key():
    try:
        key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        key = ""
    return key or os.getenv("GEMINI_API_KEY", "")

# ---------------- AI IMAGE ANALYSIS ----------------

st.header("📸 AI Vision Scanner")

camera_photo = st.camera_input(t["scan"])
uploaded_photo = st.file_uploader(
    t["upload"],
    type=["jpg", "jpeg", "png"]
)

photo = camera_photo if camera_photo is not None else uploaded_photo

if photo:
    st.image(photo, use_container_width=True)

    if st.button(t["analyze"], type="primary"):
        api_key = get_api_key()

        if not api_key:
            st.error(t["no_key"])
        else:
            language_instructions = {
                "kk": "Қазақ тілінде жауап бер.",
                "ru": "Отвечай на русском языке.",
                "en": "Answer in English."
            }

            with st.spinner("AI is analyzing..."):
                try:
                    client = OpenAI(api_key=api_key, base_url="https://generativelanguage.googleapis.com/v1beta/openai/")
                    image_data = base64.b64encode(
                        photo.getvalue()
                    ).decode("utf-8")

                    response = client.chat.completions.create(
                        model="gemini-3.5-flash-lite",
                        response_format={"type": "json_object"},
                        messages=[
                            {
                                "role": "system",
                                "content": f"""
You are AI EcoStation, an expert waste recognition assistant.
{language_instructions[lang]}

Analyze the uploaded image carefully.
Never invent a material if it cannot be seen.
If uncertain, clearly say so.
Do not claim that a local recycling center accepts an item
unless that information has been verified.

Return JSON:
{{
"name": "Item name",
"category": "Waste category",
"material": "Material",
"confidence": "High, medium or low",
"recycling": "Sorting instructions",
"environment": "Environmental impact",
"advice": "Helpful eco advice"
}}
"""
                            },
                            {
                                "role": "user",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "Analyze this waste item."
                                    },
                                    {
                                        "type": "image_url",
                                        "image_url": {
                                            "url": (
                                                f"data:{photo.type or 'image/jpeg'};"
                                                f"base64,{image_data}"
                                            )
                                        }
                                    }
                                ]
                            }
                        ]
                    )

                    result = json.loads(
                        response.choices[0].message.content
                    )

                    st.session_state["last_result"] = result
                    st.session_state["last_scan_id"] = add_scan(
                        username,
                        result.get("name", "Unknown"),
                        result.get("material", "Unknown")
                    )
                    st.session_state["last_scan_user"] = username

                except Exception as error:
                    st.error(t["error"])
                    st.caption(str(error))

# ---------------- DISPLAY RESULT ----------------

result = st.session_state.get("last_result")

if result and st.session_state.get("last_scan_user") == username:
    st.header("🔍 " + t["result"])

    st.write("**" + t["material"] + ":**",
             result.get("material", "Unknown"))
    st.write("**" + t["category"] + ":**",
             result.get("category", "Unknown"))
    st.write("**Confidence:**",
             result.get("confidence", "Unknown"))

    st.subheader("♻️ " + t["recycling"])
    st.write(result.get("recycling", ""))

    st.subheader("🌍 " + t["impact"])
    st.write(result.get("environment", ""))

    st.subheader("🤖 " + t["advisor"])
    st.write(result.get("advice", ""))

    st.warning(t["demo"])

    if st.button(t["confirm"]):
        scan_id = st.session_state.get("last_scan_id")
        success = confirm_scan(scan_id, username, 10)

        if success:
            st.success("Demo: +10 Eco Points!")
        else:
            st.warning("Бұл сканерлеуге бонус бұрын берілген.")
# ---------- Таза: эко-чат ----------
    st.markdown("## 🐾 Таза — эко-көмекші")
    st.caption("Қалдық туралы сұраңыз — Таза сұрыптау жолын көрсетеді!")

    st.session_state.setdefault(
        "taza_messages",
        [{"role": "assistant", "content": "Сәлем! Мен Тазамын 🐾 Қандай қалдықты сұрыптаймыз?"}]
    )
    st.session_state.setdefault("taza_quest_done", False)

    def taza_reply(question):
        text = question.lower()

        if any(word in text for word in ["пластик", "пэт", "бутылка", "бөтелке"]):
            return "Пластик бөтелкені босатып, шайып, мүмкін болса қақпағын бөлек тапсырыңыз ♻️"
        elif any(word in text for word in ["қағаз", "бумага", "картон", "дәптер"]):
            return "Қағаз бен картон құрғақ әрі таза болуы керек. Оларды қағаз қабылдау орнына өткізіңіз 📄"
        elif any(word in text for word in ["шыны", "стекло", "банка"]):
            return "Шыны ыдысты шайып, сындырмай тапсырыңыз. Қабылдау шартын картадан тексеріңіз 🫙"
        elif any(word in text for word in ["батарея", "батарейка", "аккумулятор"]):
            return "Батареяны жалпы қоқысқа тастамаңыз — арнайы қабылдау орнына өткізіңіз 🔋"
        elif any(word in text for word in ["қайда", "карта", "орын", "тапсырам"]):
            return "Карта бөлімінен қаланы таңдап, жақын қабылдау орнын қараңыз 🗺️"
        else:
            return "Заттың атауын жазыңыз немесе суретін AI Scanner арқылы тексеріңіз 📸"

    st.markdown("**Жылдам сұрақтар:**")
    col1, col2, col3 = st.columns(3)

    quick_questions = [
        (col1, "🧴 Пластик", "Пластик бөтелкені қайда тапсырамын?"),
        (col2, "📄 Қағаз", "Қағазды қалай сұрыптаймын?"),
        (col3, "🔋 Батарея", "Батареяны қайда тапсырамын?"),
    ]

    for i, (column, label, question) in enumerate(quick_questions):
        if column.button(label, key=f"taza_quick_{i}"):
            st.session_state.taza_messages.append(
                {"role": "user", "content": question}
            )
            st.session_state.taza_messages.append(
                {"role": "assistant", "content": taza_reply(question)}
            )
            st.rerun()

    for message in st.session_state.taza_messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])

    user_question = st.chat_input("Қандай қалдық туралы білгіңіз келеді?")

    if user_question:
        st.session_state.taza_messages.append(
            {"role": "user", "content": user_question}
        )
        st.session_state.taza_messages.append(
            {"role": "assistant", "content": taza_reply(user_question)}
        )
        st.rerun()

    # ---------- Эко-тапсырма ----------
    st.markdown("### 🌱 Бүгінгі эко-тапсырма")
    st.write("Бір пластик бөтелкені шайып, қайта өңдеуге дайындаңыз.")

    if st.session_state.taza_quest_done:
        st.success("Тапсырма орындалды! Сізге +5 Eco Points қосылды 🎉")
    elif st.button("✅ Тапсырманы орындадым", key="taza_daily_quest"):
        with connect_db() as con:
            result = con.execute(
                "UPDATE users SET points = points + 5 WHERE username = ?",
                (username,)
            )

        if result.rowcount > 0:
            st.session_state.taza_quest_done = True
            st.success("Жарайсың! Сізге +5 Eco Points қосылды 🐾")
            st.rerun()
        else:
            st.error("Пайдаланушы табылмады. Аккаунтқа қайта кіріп көріңіз.")
# ---------------- ECO MAP ALMATY ----------------

selected_city = "Алматы"


title1 = "Give waste"
title2 = "a second life."
subtitle = "Find recycling points in Almaty. Start sorting today."
footer1 = "01 / ECO MAP"
footer2 = "A CLEAN CITY IS EVERYONE'S BUSINESS" 
language_code = str(lang).strip().casefold()
language_label = str(language).strip().casefold()

if language_code.startswith(("kz", "kk", "kaz", "қазақ")) or language_label.startswith(("kz", "қазақ")):
    tag = "AI ECOSTATION • АЛМАТЫ"
    title1 = "Қалдыққа"
    title2 = "екінші өмір сыйла."
    subtitle = "Алматыдағы қабылдау орындарын тап. Сұрыптауды бүгіннен баста."
    footer1 = "01 / ЭКО-КАРТА"
    footer2 = "ТАЗА ҚАЛА — ОРТАҚ ІС"

elif language_code.startswith(("ru", "rus", "рус")) or language_label.startswith(("ru", "рус")):
    tag = "AI ECOSTATION • АЛМАТЫ"
    title1 = "Дай отходам"
    title2 = "вторую жизнь."
    subtitle = "Найди пункты приёма отходов в Алматы. Начни сортировать сегодня."
    footer1 = "01 / ЭКО-КАРТА"
    footer2 = "ЧИСТЫЙ ГОРОД — ОБЩЕЕ ДЕЛО"

else:
    tag = "AI ECOSTATION • ALMATY"
    title1 = "Give waste"
    title2 = "a second life."
    subtitle = "Find recycling points in Almaty. Start sorting today."
    footer1 = "01 / ECO MAP"
    footer2 = "A CLEAN CITY IS EVERYONE'S BUSINESS"


st.markdown(f"""
<div class="eco-hero">
    <div class="eco-kicker">{tag}</div>
    <div class="eco-title">{title1}<br><span>{title2}</span></div>
    <div class="eco-subtitle">{subtitle}</div>
    <div class="eco-footer">
        <span>{footer1}</span>
        <span>{footer2}</span>
    </div>
</div>
""", unsafe_allow_html=True)

RECYCLING_POINTS = [
{
        "name": "АлатауЭкоВтор — Байзакова",
        "address": "Байзақова 73/1",
        "lat": 43.258295,
        "lon": 76.910458,
        "materials": ["Пластик", "Қағаз", "Шыны", "Металл",
                      "Батареялар", "Электроника", "Тетрапак"],
        "note": "Кең көлемдегі сұрыпталатын қалдықтар қабылданады."
},
{
        "name": "АлатауЭкоВтор — Нуркент",
        "address": "Нуркент 7/1",
        "lat": 43.263824,
        "lon": 76.817545,
        "materials": ["Пластик", "Қағаз", "Батареялар", "Электроника"],
        "note": "Алатау ауданындағы қабылдау пункті."
},
{
        "name": "АлатауЭкоВтор — Розыбакиева",
        "address": "Розыбакиева 247/3",
        "lat": 43.20402,
        "lon": 76.89395,
        "materials": ["Пластик", "Қағаз", "Батареялар", "Электроника"],
        "note": "Бостандық ауданындағы қабылдау пункті."
},
{
        "name": "КазМакТрейд",
        "address": "Ырысты 15а",
        "lat": 43.267322,
        "lon": 76.854502,
        "materials": ["Пластик", "Қағаз"],
        "note": "Макулатура мен пластик қабылдайды."
},
{
        "name": "Voltman — Абая",
        "address": "Абая 138/2",
        "lat": 43.237866,
        "lon": 76.885763,
        "materials": ["Аккумуляторлар"],
        "note": "Автомобиль аккумуляторлары. Үй батарейкаларын қабылдайтынын алдын ала нақтылаңыз."
},
{
        "name": "ПромТехноРесурсKZ",
        "address": "Сейфуллина 284",
        "lat": 43.2895,
        "lon": 76.9408,
        "materials": ["Электроника", "Қауіпті қалдықтар"],
        "note": "Электроника мен арнайы қалдықтарды алдын ала өтініммен қабылдайды."
}
]


def get_points_with_coordinates(selected_city):
    result_points = []

    for point in RECYCLING_POINTS:
        if point.get("city", "Алматы") != selected_city:
            continue

        if "lat" in point and "lon" in point:
            result_points.append(point.copy())

    return result_points

    

# AI анықтаған материалды автоматты таңдау
ai_material = ""
if result:
    ai_material = str(result.get("material", "")).lower()

ai_filter = "Барлығы"

if any(word in ai_material for word in ["пласт", "plastic"]):
    ai_filter = "Пластик"
elif any(word in ai_material for word in ["қағаз", "бумага", "paper", "cardboard"]):
    ai_filter = "Қағаз"
elif any(word in ai_material for word in ["шыны", "стекло", "glass"]):
    ai_filter = "Шыны"
elif any(word in ai_material for word in ["металл", "metal", "алюмин"]):
    ai_filter = "Металл"
elif any(word in ai_material for word in ["батар", "battery"]):
    ai_filter = "Батареялар"
elif any(word in ai_material for word in ["электро", "electronic"]):
    ai_filter = "Электроника"

material_options = [
    "Барлығы", "Пластик", "Қағаз", "Шыны",
    "Металл", "Батареялар", "Аккумуляторлар",
    "Электроника", "Қауіпті қалдықтар", "Тетрапак"
]

default_index = (
    material_options.index(ai_filter)
    if ai_filter in material_options else 0
)

selected_material = st.selectbox(
    "♻️ Қандай қалдық тапсырасыз?",
    material_options,
    index=default_index
)

if result and ai_filter != "Барлығы":
    st.info(
        f"AI анықтаған материал: {result.get('material', '')}. "
        f"Сүзгі автоматты түрде «{ai_filter}» болып таңдалды."
    )

with st.spinner("Алматыдағы пункттердің координаттары анықталуда..."):
    try:
        points = get_points_with_coordinates(selected_city)
    except Exception:
        points = []

if not points:
    st.warning(
        "Карта координаттарын жүктеу мүмкін болмады. "
        "Интернет байланысын тексеріп, кейін қайталап көріңіз."
    )
else:
    filtered_points = [
        point for point in points
        if selected_material == "Барлығы"
        or selected_material in point["materials"]
    ]
    city_centers = {
    "Алматы": [43.2389, 76.8897],
}

    eco_map = folium.Map(
        location=city_centers[selected_city],
        zoom_start=11,
        control_scale=True
    )

    for point in filtered_points:
        popup_text = (
            f"<b>{point['name']}</b><br>"
            f"{point['address']}, Алматы<br>"
            f"Қабылдайды: {', '.join(point['materials'])}<br>"
            f"{point['note']}"
        )

        folium.Marker(
            location=[point["lat"], point["lon"]],
            tooltip=point["name"],
            popup=folium.Popup(popup_text, max_width=320),
            icon=folium.Icon(
                color="green",
                icon="recycle",
                prefix="fa"
            )
        ).add_to(eco_map)

    st.metric("Көрсетілген қабылдау орындары", len(filtered_points))

    st_folium(
        eco_map,
        width=1100,
        height=550,
        returned_objects=[]
    )

    st.subheader("📍 Қабылдау орындарының тізімі")

    for point in filtered_points:
        with st.expander(point["name"]):
            st.write("**Мекенжайы:**", point["address"])
            st.write("**Қабылдайды:**", ", ".join(point["materials"]))
            st.write(point["note"])

            map_link = (
                "https://www.google.com/maps/search/?api=1&query="
                + point["address"].replace(" ", "+")
                + "+Almaty"
            )
            st.markdown(f"[Картадан ашу ↗]({map_link})")

st.caption(
    "Дереккөз: ECO.ALM. Мекенжайлар мен қабылдау шарттарын "
    "бармас бұрын нақтылап алыңыз."
)
st.markdown("[ECO.ALM — Алматының қабылдау орындары](https://ecoalm.com/map)")
# ---------------- COUPON STORE ----------------

st.header("🎟️ " + t["coupons"])

coupon_list = [
    {"title": "Eco Café — 10% discount", "cost": 200},
    {"title": "Eco Market — 15% discount", "cost": 350},
    {"title": "Eco Shop — 20% discount", "cost": 500}
]

for coupon in coupon_list:
    with st.container(border=True):
        st.subheader(coupon["title"])
        st.write(f"Cost: {coupon['cost']} EP")

        if st.button(
            f"Get coupon — {coupon['cost']} EP",
            key="coupon_" + str(coupon["cost"])
        ):
            code = redeem_coupon(
                username,
                coupon["cost"],
                coupon["title"]
            )

            if code:
                st.success("Your demo coupon code: " + code)
            else:
                st.error("Not enough Eco Points.")

# ---------------- MY COUPONS ----------------

st.header("🎫 " + t["mycoupons"])

coupons = get_coupons(username)

if coupons:
    for code, title, status in coupons:
        with st.container(border=True):
            st.write("**" + title + "**")
            st.code(code)
            st.caption("DEMO COUPON — not valid at real stores")
else:
    st.write("No coupons yet.")

# ---------------- HISTORY ----------------

st.header("📚 " + t["history"])

history = get_history(username)

if history:
    for item, material, status in history:
        st.write(
            f"♻️ {item} | {material} | {status}"
        )
else:
    st.write("No scans yet.")

# ---------------- STATISTICS ----------------

st.header("📊 " + t["stats"])

with connect_db() as con:
    total = con.execute(
        "SELECT COUNT(*) FROM scans WHERE username=?",
        (username,)
    ).fetchone()[0]

    confirmed = con.execute(
        """SELECT COUNT(*) FROM scans
           WHERE username=? AND status='Demo confirmed'""",
        (username,)
    ).fetchone()[0]

col1, col2, col3 = st.columns(3)
col1.metric("Total scans", total)
col2.metric("Demo deliveries", confirmed)
col3.metric("Eco Points", get_points(username))

st.caption(
    "AI EcoStation prototype | Eco Points and coupons are demonstration features."
)