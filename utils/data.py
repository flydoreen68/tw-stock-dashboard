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
    info["industry_category"] = info["industry_category"].fillna("其他")

    # 同一支股票可能有多筆：
    # 1. 從興櫃轉上市（櫃）→ 市場別以日期最新的那一筆為準
    # 2. 同時屬於「電子工業」和細產業（例如台積電）→ 產業別優先用細產業
    latest = info.sort_values("date").drop_duplicates("stock_id", keep="last")
    specific = (
        info[info["industry_category"] != "電子工業"]
        .drop_duplicates("stock_id")
        .set_index("stock_id")["industry_category"]
    )
    info = latest.copy()
    info["industry_category"] = (
        info["stock_id"].map(specific).fillna(info["industry_category"])
    )

    # 只保留上市(twse)與上櫃(tpex)，興櫃股票 Yahoo Finance 查不到
    info = info[info["type"].isin(["twse", "tpex"])]
    info = info.sort_values("stock_id").reset_index(drop=True)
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


# ===== 類股內的個股資金流向（資料來源：臺灣證券交易所每日收盤行情）=====
TWSE_ALL_STOCKS_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"


def normalize_industry(name):
    """把不同來源的產業名稱統一，例如「水泥工業」「水泥」都變成「水泥」、「航運業」變成「航運」"""
    return str(name).replace("工業", "").rstrip("業")


def _find_quote_table(data):
    """在證交所回傳的多張表格中，找出「每日收盤行情」那一張（有證券代號和成交金額欄位）"""
    for table in data.get("tables", []):
        fields = table.get("fields", [])
        if "證券代號" in fields and "成交金額" in fields:
            return fields, table.get("data", [])
    return None, None


def _parse_sign(text):
    """「漲跌(+/-)」欄位是 HTML，例如 <p style= color:red>+</p>，取出正負號"""
    text = str(text)
    if ">-<" in text or text.strip() == "-":
        return -1
    if ">+<" in text or text.strip() == "+":
        return 1
    return 0


def _fetch_stocks_raw(date_str):
    """向證交所抓某一天（YYYYMMDD）所有上市股票的收盤行情；非交易日回傳 None"""
    time.sleep(1)  # 對證交所客氣一點
    resp = requests.get(
        TWSE_ALL_STOCKS_URL,
        params={"date": date_str, "type": "ALLBUT0999", "response": "json"},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    data = resp.json()
    if data.get("stat") != "OK":
        return None
    fields, rows = _find_quote_table(data)
    if not rows:
        return None

    df = pd.DataFrame(rows, columns=fields)
    out = pd.DataFrame({
        "代號": df["證券代號"].str.strip(),
        "名稱": df["證券名稱"].str.strip(),
        "成交金額": pd.to_numeric(df["成交金額"].str.replace(",", ""), errors="coerce"),
        "收盤價": pd.to_numeric(df["收盤價"].str.replace(",", ""), errors="coerce"),
    })
    sign = df["漲跌(+/-)"].map(_parse_sign) if "漲跌(+/-)" in df.columns else 0
    diff = pd.to_numeric(df["漲跌價差"].str.replace(",", ""), errors="coerce")
    out["漲跌"] = sign * diff
    out["date"] = pd.to_datetime(date_str)
    return out


@st.cache_data(ttl=7 * 86400)
def _fetch_stocks_past(date_str):
    return _fetch_stocks_raw(date_str)


@st.cache_data(ttl=1800)
def _fetch_stocks_today(date_str):
    return _fetch_stocks_raw(date_str)


def load_stock_history(dates):
    """依照類股資料已經找到的交易日，抓同樣日期的個股收盤行情"""
    today = pd.Timestamp.now(tz="Asia/Taipei").normalize().tz_localize(None)
    frames = []
    for day in sorted(pd.to_datetime(dates)):  # 統一轉成 Timestamp，才能用 strftime
        fetch = _fetch_stocks_today if day == today else _fetch_stocks_past
        df = fetch(day.strftime("%Y%m%d"))
        if df is not None:
            frames.append(df)
    if not frames:
        return None
    return pd.concat(frames, ignore_index=True)


@st.cache_data(ttl=86400)
def load_twse_industry_map():
    """上市股票 → 產業（已統一名稱）。同一支股票有多個產業時，排除「電子工業」這種總類"""
    info = finmind_get("TaiwanStockInfo")
    if info is None:
        return None
    info = info[(info["type"] == "twse") & (info["industry_category"] != "電子工業")]
    info = info.dropna(subset=["industry_category"])
    return pd.DataFrame({
        "代號": info["stock_id"],
        "產業": info["industry_category"].map(normalize_industry),
    }).drop_duplicates()


def compute_stock_flow(stock_hist, industry_map, sector_names):
    """計算每支股票：最新成交金額、和前幾日平均相比的增減、漲跌幅，並標上所屬類股"""
    latest_date = stock_hist["date"].max()
    latest = stock_hist[stock_hist["date"] == latest_date].set_index("代號")
    past = stock_hist[stock_hist["date"] < latest_date]

    flow = latest[["名稱", "成交金額", "收盤價", "漲跌"]].copy()
    flow["平均成交金額"] = past.groupby("代號")["成交金額"].mean()
    flow["成交金額(億)"] = flow["成交金額"] / 1e8
    flow["資金增減(億)"] = (flow["成交金額"] - flow["平均成交金額"]) / 1e8
    flow["量能變化(%)"] = (flow["成交金額"] / flow["平均成交金額"] - 1) * 100
    prev_close = flow["收盤價"] - flow["漲跌"]
    flow["漲跌幅(%)"] = flow["漲跌"] / prev_close * 100
    flow = attach_sector(flow.reset_index(), industry_map, sector_names)
    return flow.dropna(subset=["平均成交金額", "成交金額"])


def attach_sector(df, industry_map, sector_names):
    """幫每支股票標上所屬類股：產業名稱統一後，再換回類股頁使用的顯示名稱"""
    display = {normalize_industry(s): s for s in sector_names}
    mapping = industry_map[industry_map["產業"].isin(display)].drop_duplicates("代號")
    df = df.merge(mapping, on="代號", how="inner")
    df["類股"] = df["產業"].map(display)
    return df


# ===== 三大法人類股買賣超（資料來源：臺灣證券交易所 三大法人買賣超日報）=====
TWSE_INST_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"

# 證交所的欄位名稱 → 合併成三大法人（外資包含外資自營商）
INST_COLUMNS = {
    "外資": ["外陸資買賣超股數(不含外資自營商)", "外資自營商買賣超股數"],
    "投信": ["投信買賣超股數"],
    "自營商": ["自營商買賣超股數"],
}


def _fetch_inst_raw(date_str):
    """向證交所抓某一天所有上市股票的三大法人買賣超（單位：股）；尚未公布或非交易日回傳 None"""
    time.sleep(1)  # 對證交所客氣一點
    resp = requests.get(
        TWSE_INST_URL,
        params={"date": date_str, "selectType": "ALLBUT0999", "response": "json"},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    data = resp.json()
    if data.get("stat") != "OK" or not data.get("data"):
        return None

    df = pd.DataFrame(data["data"], columns=data["fields"])
    out = pd.DataFrame({"代號": df["證券代號"].str.strip()})
    for group, cols in INST_COLUMNS.items():
        found = [c for c in cols if c in df.columns]
        if not found:
            raise ValueError(f"證交所法人資料找不到「{cols[0]}」欄位，格式可能已改變")
        total = 0
        for c in found:
            total = total + pd.to_numeric(df[c].str.replace(",", ""), errors="coerce").fillna(0)
        out[group] = total
    out["date"] = pd.to_datetime(date_str)
    return out


@st.cache_data(ttl=7 * 86400)
def _fetch_inst_past(date_str):
    return _fetch_inst_raw(date_str)


@st.cache_data(ttl=1800)  # 法人資料約下午 3 點後才陸續公布，30 分鐘後再試
def _fetch_inst_today(date_str):
    return _fetch_inst_raw(date_str)


def load_inst_history(dates):
    """抓指定交易日的三大法人個股買賣超"""
    today = pd.Timestamp.now(tz="Asia/Taipei").normalize().tz_localize(None)
    frames = []
    for day in sorted(pd.to_datetime(dates)):  # 統一轉成 Timestamp，才能用 strftime
        fetch = _fetch_inst_today if day == today else _fetch_inst_past
        df = fetch(day.strftime("%Y%m%d"))
        if df is not None:
            frames.append(df)
    if not frames:
        return None
    return pd.concat(frames, ignore_index=True)


def compute_inst_by_stock(inst_hist, stock_hist, industry_map, sector_names):
    """把法人買賣超股數 × 當天收盤價，估算成金額（億），並標上類股"""
    merged = inst_hist.merge(
        stock_hist[["代號", "date", "收盤價"]], on=["代號", "date"], how="inner"
    )
    for group in INST_COLUMNS:
        merged[group] = merged[group] * merged["收盤價"] / 1e8  # 股數 × 價格 → 億元
    merged["合計"] = merged[list(INST_COLUMNS)].sum(axis=1)
    return attach_sector(merged, industry_map, sector_names)


def summarize_inst_by_sector(inst_stocks, latest_only):
    """依類股加總法人買賣超：只看最新一天，或整段期間累計"""
    data = inst_stocks
    if latest_only:
        data = inst_stocks[inst_stocks["date"] == inst_stocks["date"].max()]
    cols = list(INST_COLUMNS) + ["合計"]
    return data.groupby("類股")[cols].sum().reset_index()
