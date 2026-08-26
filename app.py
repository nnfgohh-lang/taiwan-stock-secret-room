import os
import re
import hmac
from datetime import datetime

import pandas as pd
import streamlit as st


st.set_page_config(page_title="會議紀錄研究站", page_icon="📈", layout="wide")

SHEET_ID = "185ZZVNKW072jXhso7rRmpIHDw0EnfjiRjtP3HEEiqSY"
DEFAULT_GID = "598879592"

ALIASES = {
    "date": ["日期", "會議日期", "date", "meeting date", "時間"],
    "ticker": ["ticker", "股票代號", "代號", "股號", "code"],
    "company": ["公司", "公司名稱", "股票名稱", "名稱", "company"],
    "industry": ["產業", "產業別", "類別", "industry", "sector"],
    "content": ["會議紀錄", "紀錄", "內容", "重點", "摘要", "memo", "notes", "content"],
    "title": ["會議名稱", "來源", "標題", "主題", "title", "meeting"],
    "link": ["連結", "網址", "url", "link"],
}


def secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


def require_login():
    """顯示登入頁；密碼可由 Streamlit Secrets 的 APP_PASSWORD 覆蓋。"""
    if st.session_state.get("authenticated", False):
        return

    st.markdown("<div style='height:8vh'></div>", unsafe_allow_html=True)
    left, center, right = st.columns([1, 1.15, 1])
    with center:
        with st.container(border=True):
            st.markdown("## 🔐 會議紀錄研究站")
            st.caption("請輸入密碼後繼續")
            with st.form("login_form"):
                entered = st.text_input("密碼", type="password", autocomplete="current-password")
                submitted = st.form_submit_button("登入", use_container_width=True, type="primary")
            if submitted:
                expected = str(secret("APP_PASSWORD", "2026"))
                if hmac.compare_digest(entered, expected):
                    st.session_state["authenticated"] = True
                    st.rerun()
                else:
                    st.error("密碼錯誤，請重新輸入。")
    st.stop()


def normalize_ticker(value):
    if pd.isna(value):
        return ""
    text = str(value).strip()
    return re.sub(r"\.0$", "", text)


def detect_column(columns, kind):
    normalized = {str(c).strip().lower(): c for c in columns}
    for alias in ALIASES[kind]:
        if alias.lower() in normalized:
            return normalized[alias.lower()]
    for c in columns:
        name = str(c).strip().lower()
        if any(alias.lower() in name for alias in ALIASES[kind]):
            return c
    return None


@st.cache_data(ttl=60, show_spinner=False)
def load_public_sheet(sheet_id, gid, cache_buster):
    del cache_buster
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"
    return pd.read_csv(url)


@st.cache_data(ttl=60, show_spinner=False)
def load_private_sheet(sheet_id, worksheet_name, service_account_json, cache_buster):
    del cache_buster
    import json
    import gspread
    from google.oauth2.service_account import Credentials

    info = json.loads(service_account_json) if isinstance(service_account_json, str) else service_account_json
    scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    credentials = Credentials.from_service_account_info(info, scopes=scopes)
    client = gspread.authorize(credentials)
    worksheet = client.open_by_key(sheet_id).worksheet(worksheet_name)
    return pd.DataFrame(worksheet.get_all_records())


def load_data(sheet_id, gid, worksheet_name, refresh_token):
    service_account = secret("gcp_service_account", "")
    if service_account:
        return load_private_sheet(sheet_id, worksheet_name, service_account, refresh_token)
    return load_public_sheet(sheet_id, gid, refresh_token)


def parse_date(series):
    text = series.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    yyyymmdd = text.str.fullmatch(r"\d{8}")
    parsed = pd.to_datetime(text, errors="coerce")
    if yyyymmdd.any():
        parsed.loc[yyyymmdd] = pd.to_datetime(text.loc[yyyymmdd], format="%Y%m%d", errors="coerce")
    return parsed


def compact(text, limit=340):
    value = re.sub(r"\s+", " ", str(text)).strip()
    return value if len(value) <= limit else value[:limit].rstrip() + "…"


def fallback_summary(rows, cols):
    date_col, content_col = cols["date"], cols["content"]
    ordered = rows.copy()
    if date_col:
        ordered["_date"] = parse_date(ordered[date_col])
        ordered = ordered.sort_values("_date", ascending=False)
    texts = [compact(v, 220) for v in ordered[content_col].dropna().astype(str) if str(v).strip()]
    if not texts:
        return "目前沒有可摘要的會議內容。"
    latest = texts[:3]
    old = texts[-2:] if len(texts) > 3 else []
    lines = [f"共整理 {len(rows)} 筆會議紀錄。", "\n近期重點："]
    lines.extend(f"- {x}" for x in latest)
    if old:
        lines.append("\n較早期脈絡：")
        lines.extend(f"- {x}" for x in old)
    return "\n".join(lines)


@st.cache_data(ttl=600, show_spinner=False)
def gemini_summary(payload, api_key, model):
    from google import genai

    client = genai.Client(api_key=api_key)
    prompt = """你是台股研究助理。請只依據下列會議紀錄，用繁體中文整理：
1. 從過往到最近的變化
2. 最新亮點與風險
3. 公司揭露的預估數字（保留期間、單位與不確定性）
4. 產能、產品、客戶或合作進度
不得把推測寫成事實；若資料未揭露請明說。內容精簡、適合投資研究閱讀。

會議紀錄：
""" + payload
    response = client.models.generate_content(model=model, contents=prompt)
    return response.text


def render_timeline(rows, cols):
    date_col, title_col = cols["date"], cols["title"]
    link_col, content_col = cols["link"], cols["content"]
    view = rows.copy()
    if date_col:
        view["_date"] = parse_date(view[date_col])
        view = view.sort_values("_date", ascending=False, na_position="last")
    for _, row in view.iterrows():
        date_text = str(row.get(date_col, "日期未填")) if date_col else "日期未填"
        title = str(row.get(title_col, "會議紀錄")) if title_col else "會議紀錄"
        with st.container(border=True):
            st.markdown(f"**{date_text}｜{title}**")
            st.write(str(row.get(content_col, "")))
            if link_col and pd.notna(row.get(link_col)) and str(row.get(link_col)).startswith("http"):
                st.link_button("開啟原始資料", str(row.get(link_col)))


st.markdown("""
<style>
:root {color-scheme: light;}
.stApp {background:#FFFDFC; color:#2A2421;}
.block-container {padding-top: 2rem; max-width: 1280px;}
[data-testid="stMetric"] {background:#fff8ef; border:1px solid #ead8c4; padding:14px; border-radius:12px;}
h1,h2,h3 {letter-spacing:-0.02em;}
button[kind="primary"], .stButton button {border-color:#A33A2B;}
</style>
""", unsafe_allow_html=True)

require_login()

st.title("📈 會議紀錄研究站")
st.caption("搜尋個股與產業、彙整歷次會議，並追蹤最新變化")

with st.sidebar:
    if st.button("登出", use_container_width=True):
        st.session_state["authenticated"] = False
        st.rerun()
    st.divider()
    st.header("資料來源")
    sheet_id = st.text_input("Google Sheet ID", value=secret("sheet_id", SHEET_ID))
    gid = st.text_input("工作表 GID（公開 Sheet）", value=secret("sheet_gid", DEFAULT_GID))
    worksheet_name = st.text_input("工作表名稱（私人 Sheet）", value=secret("worksheet_name", "工作表1"))
    if st.button("立即重新整理", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
    st.caption("系統每 60 秒重新讀取一次 Sheet。")

try:
    refresh_token = datetime.now().strftime("%Y%m%d%H%M")
    df = load_data(sheet_id, gid, worksheet_name, refresh_token)
except Exception as exc:
    st.error("目前無法讀取 Google Sheet。請確認已設為『知道連結的任何人可查看』，或在 Streamlit Secrets 設定服務帳號。")
    st.code(str(exc))
    st.stop()

df.columns = [str(c).strip() for c in df.columns]
detected = {k: detect_column(df.columns, k) for k in ALIASES}

with st.sidebar.expander("欄位對應", expanded=not detected["content"]):
    options = [None] + list(df.columns)
    for key, label in [("date", "日期"), ("ticker", "Ticker"), ("company", "公司"),
                       ("industry", "產業"), ("content", "會議內容"), ("title", "會議名稱"), ("link", "來源連結")]:
        current = detected[key]
        detected[key] = st.selectbox(label, options, index=options.index(current) if current in options else 0)

if not detected["content"]:
    st.warning("請在左側指定『會議內容』欄位。")
    st.stop()

c1, c2 = st.columns([1, 1])
with c1:
    ticker_query = st.text_input("搜尋 Ticker", placeholder="例如：2330；大盤請輸入 9999")
with c2:
    industry_query = st.text_input("搜尋產業關鍵字", placeholder="例如：半導體、伺服器、金融")

filtered = df.copy()
if ticker_query:
    if not detected["ticker"]:
        st.warning("資料中尚未指定 Ticker 欄位。")
    else:
        wanted = normalize_ticker(ticker_query).lower()
        filtered = filtered[filtered[detected["ticker"]].map(normalize_ticker).str.lower() == wanted]
if industry_query:
    if detected["industry"]:
        filtered = filtered[filtered[detected["industry"]].astype(str).str.contains(industry_query, case=False, na=False)]
    else:
        # 現有 Sheet 沒有獨立產業欄時，以股票名稱及會議內容做關鍵字搜尋。
        search_columns = [c for c in [detected["company"], detected["content"]] if c]
        mask = pd.Series(False, index=filtered.index)
        for column in search_columns:
            mask |= filtered[column].astype(str).str.contains(industry_query, case=False, na=False)
        filtered = filtered[mask]

company_label = "全部會議紀錄"
if ticker_query:
    company_label = ticker_query
    if detected["company"] and not filtered.empty:
        company_label += f"｜{filtered.iloc[0][detected['company']]}"
elif industry_query:
    company_label = f"產業：{industry_query}"

m1, m2, m3 = st.columns(3)
m1.metric("符合紀錄", f"{len(filtered):,} 筆")
if detected["date"] and not filtered.empty:
    dates = parse_date(filtered[detected["date"]])
    latest_date = dates.max()
    m2.metric("最新會議", latest_date.strftime("%Y-%m-%d") if pd.notna(latest_date) else "日期未辨識")
else:
    m2.metric("最新會議", "—")
m3.metric("資料更新", datetime.now().strftime("%H:%M"))

if filtered.empty:
    st.info("找不到符合條件的紀錄，請換一個 Ticker 或產業關鍵字。")
    st.stop()

st.subheader(f"AI 重點摘要｜{company_label}")
api_key = secret("GEMINI_API_KEY", os.getenv("GEMINI_API_KEY", ""))
model = secret("GEMINI_MODEL", "gemini-3.1-flash-lite")
payload_rows = filtered.copy()
if detected["date"]:
    payload_rows["_date"] = parse_date(payload_rows[detected["date"]])
    payload_rows = payload_rows.sort_values("_date", ascending=False)
payload = "\n\n".join(
    f"日期：{row.get(detected['date'], '') if detected['date'] else ''}\n內容：{row.get(detected['content'], '')}"
    for _, row in payload_rows.head(50).iterrows()
)[:60000]
with st.container(border=True):
    if api_key:
        try:
            with st.spinner("正在整理歷次變化…"):
                st.markdown(gemini_summary(payload, api_key, model))
        except Exception as exc:
            st.warning("AI 摘要暫時無法使用，先顯示基本摘要。")
            st.markdown(fallback_summary(filtered, detected))
            with st.expander("錯誤資訊"):
                st.code(str(exc))
    else:
        st.markdown(fallback_summary(filtered, detected))
        st.caption("在 Streamlit Secrets 加入 GEMINI_API_KEY 後，會自動改用 Gemini 產生跨期摘要。")

st.subheader("會議時間軸｜新到舊")
render_timeline(filtered, detected)
