"""資料取得與整理：FinMind API、Yahoo Finance"""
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
