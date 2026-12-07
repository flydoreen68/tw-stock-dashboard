"""資料取得與整理：FinMind API、Yahoo Finance、臺灣證券交易所"""
import time

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"


def get_finmind_token():
    """從 secrets.toml（本機）或 Streamlit Cloud 的 Secrets 讀取 token"""
    try:
        return st.secrets["FINMIND_TOKEN"]
    except Exception:
        return ""  # 沒有設定 token 時回傳空字串


@st.cache_data(ttl=3600)
def finmind_get(dataset, code="", start_date=""):
    """通用的 FinMind 查詢函式：成功回傳 DataFrame，失敗回傳 None"""
    token = get_finmind_token()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    params = {"dataset": dataset}
    if code:
        params["data_id"] = code
    if start_date:
        params["start_date"] = start_date
    resp = requests.get(FINMIND_URL, headers=headers, params=params, timeout=15)
    data = resp.json()
    if resp.status_code != 200 or not data.get("data"):
        return None
    return pd.DataFrame(data["data"])


@st.cache_data(ttl=86400)  # 股票清單一天更新一次就夠了
def load_stock_list():
    """取得上市、上櫃股票清單（含名稱、產業別），供搜尋使用"""
    info = finmind_get("TaiwanStockInfo")
    if info is None:
        return None
    # 同一支股票可能有多筆（例如從興櫃轉上市），保留日期最新的那一筆
    info = info.sort_values("date").drop_duplicates("stock_id", keep="last")
    # 只保留上市(twse)與上櫃(tpex)，興櫃股票 Yahoo Finance 查不到
    info = info[info["type"].isin(["twse", "tpex"])]
    info = info.sort_values("stock_id").reset_index(drop=True)
    info["industry_category"] = info["industry_category"].fillna("其他")
    info["label"] = (
        info["stock_id"] + " " + info["stock_name"] + "（" + info["industry_category"] + "）"
    )
    return info


@st.cache_data(ttl=3600)
def load_price(code, period, first_suffix=".TW"):
    """從 Yahoo Finance 抓股價：先試清單上記載的市場，找不到再試另一個"""
    suffixes = [".TW", ".TWO"] if first_suffix == ".TW" else [".TWO", ".TW"]
    for suffix in suffixes:
        df = yf.Ticker(f"{code}{suffix}").history(period=period)
        if not df.empty:
            return df, suffix
    return None, None


def add_moving_averages(df):
    """加上 5、20、60 日均線"""
    df = df.copy()
    df["MA5"] = df["Close"].rolling(5).mean()    # 週線
    df["MA20"] = df["Close"].rolling(20).mean()  # 月線
    df["MA60"] = df["Close"].rolling(60).mean()  # 季線
    return df


@st.cache_data(ttl=3600)
def load_institutional(code, start_date):
    """三大法人買賣超，整理成「日期 × 法人」的表格（單位：張）"""
    raw = finmind_get("TaiwanStockInstitutionalInvestorsBuySell", code, start_date)
    if raw is None:
        return None

    raw["net"] = (raw["buy"] - raw["sell"]) / 1000  # 股 → 張

    # 把 FinMind 的細項分類合併成三大法人
    group_map = {
        "Foreign_Investor": "外資",
        "Foreign_Dealer_Self": "外資",
        "Investment_Trust": "投信",
        "Dealer_self": "自營商",
        "Dealer_Hedging": "自營商",
        "Dealer": "自營商",
    }
    raw["group"] = raw["name"].map(group_map)

    table = raw.pivot_table(index="date", columns="group", values="net", aggfunc="sum").fillna(0)
    for col in ["外資", "投信", "自營商"]:
        if col not in table.columns:
            table[col] = 0
    table = table[["外資", "投信", "自營商"]]
    table["合計"] = table.sum(axis=1)
    return table


def prepare_month_revenue(raw):
    """整理月營收，並計算年增率（YoY）"""
    rev = raw[["revenue_year", "revenue_month", "revenue"]].copy()
    rev = rev.sort_values(["revenue_year", "revenue_month"])

    # 做一份「去年同月」的表：年份 +1，再用年份＋月份對回今年
    last_year = rev.copy()
    last_year["revenue_year"] += 1
    last_year = last_year.rename(columns={"revenue": "revenue_ly"})
    rev = rev.merge(last_year, on=["revenue_year", "revenue_month"], how="left")

    rev["yoy"] = (rev["revenue"] / rev["revenue_ly"] - 1) * 100
    rev["label"] = (
        rev["revenue_year"].astype(str) + "-" + rev["revenue_month"].astype(str).str.zfill(2)
    )
    rev["revenue_e8"] = rev["revenue"] / 1e8  # 元 → 億元
    return rev


def prepare_quarterly(raw):
    """整理每季 EPS 與毛利率"""
    table = raw.pivot_table(index="date", columns="type", values="value", aggfunc="first")
    result = pd.DataFrame(index=table.index)
    result["EPS"] = table["EPS"] if "EPS" in table.columns else None
    if "GrossProfit" in table.columns and "Revenue" in table.columns:
        result["毛利率"] = table["GrossProfit"] / table["Revenue"] * 100

    # 日期轉成「2026Q3」這種季度標籤
    dates_q = pd.to_datetime(result.index)
    result.index = [f"{d.year}Q{(d.month - 1) // 3 + 1}" for d in dates_q]
    return result


# ===== 類股資金動向（資料來源：臺灣證券交易所）=====
TWSE_SECTOR_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/BFIAMU"

# 證交所的「電子」和「化學生技醫療」是其他類股加總而成，要排除以免重複計算
SECTOR_AGGREGATES = ["電子", "化學生技醫療"]
ELECTRONICS = [
    "半導體", "電腦及週邊設備", "光電", "通信網路",
    "電子零組件", "電子通路", "資訊服務", "其他電子",
]


def _fetch_sector_raw(date_str):
    """向證交所抓某一天（YYYYMMDD）上市各類股的成交量值；非交易日回傳 None"""
    time.sleep(1)  # 對證交所客氣一點，避免查詢太快被暫時封鎖（有快取時不會執行到這裡）
    resp = requests.get(
        TWSE_SECTOR_URL,
        params={"date": date_str, "response": "json"},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=15,
    )
    data = resp.json()  # 如果被證交所擋下，回傳的不是 JSON，這裡會出錯
    if data.get("stat") != "OK" or not data.get("data"):
        return None

    df = pd.DataFrame(data["data"], columns=data["fields"])
    df["類股"] = df["分類指數名稱"].str.strip().str.replace("類指數", "", regex=False)
    df["成交金額"] = pd.to_numeric(df["成交金額"].str.replace(",", ""), errors="coerce")
    df["漲跌點數"] = pd.to_numeric(df["漲跌指數"].str.replace(",", ""), errors="coerce")
    df = df[~df["類股"].isin(SECTOR_AGGREGATES)]
    df["date"] = pd.to_datetime(date_str)
    return df[["date", "類股", "成交金額", "漲跌點數"]]


@st.cache_data(ttl=7 * 86400)  # 過去的資料不會變，快取 7 天
def _fetch_sector_past(date_str):
    return _fetch_sector_raw(date_str)


@st.cache_data(ttl=1800)  # 今天的資料可能還沒公布，30 分鐘後再試
def _fetch_sector_today(date_str):
    return _fetch_sector_raw(date_str)


def load_sector_history(n_days):
    """取得最近 n_days + 1 個交易日的類股成交資料（最新一天 + 前 n_days 天當比較基準）"""
    today = pd.Timestamp.now(tz="Asia/Taipei").normalize().tz_localize(None)
    frames = []
    day = today
    for _ in range(n_days * 2 + 15):  # 最多往回找這麼多天，避免無限迴圈
        if len(frames) >= n_days + 1:
            break
        if day.weekday() < 5:  # 週六、週日不開盤，直接跳過不查詢
            date_str = day.strftime("%Y%m%d")
            fetch = _fetch_sector_today if day == today else _fetch_sector_past
            df = fetch(date_str)
            if df is not None:
                frames.append(df)
        day -= pd.Timedelta(days=1)

    if not frames:
        return None
    return pd.concat(frames, ignore_index=True)


def compute_sector_flow(hist):
    """計算各類股的成交金額占比，以及和前幾日平均相比的變化（資金流入／流出）"""
    hist = hist.copy()
    daily_total = hist.groupby("date")["成交金額"].transform("sum")
    hist["占比"] = hist["成交金額"] / daily_total * 100

    latest_date = hist["date"].max()
    latest = hist[hist["date"] == latest_date].set_index("類股")
    past = hist[hist["date"] < latest_date]

    flow = latest[["成交金額", "漲跌點數", "占比"]].copy()
    flow["平均占比"] = past.groupby("類股")["占比"].mean()
    flow["占比變化"] = flow["占比"] - flow["平均占比"]  # 正數＝資金相對流入
    flow["成交金額(億)"] = flow["成交金額"] / 1e8
    flow["族群"] = ["電子" if s in ELECTRONICS else "傳產與金融" for s in flow.index]

    share_trend = hist.pivot_table(index="date", columns="類股", values="占比")
    return flow.reset_index(), latest_date, share_trend
