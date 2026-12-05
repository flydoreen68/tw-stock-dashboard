import streamlit as st
import yfinance as yf
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
import pandas as pd

# ===== 頁面設定 =====
st.set_page_config(page_title="台股分析儀表板", page_icon="📈", layout="wide")
st.title("📈 台股分析儀表板")
st.caption("本工具僅供學習與資料分析參考，不構成任何投資建議。")

# ===== FinMind 共用設定 =====
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"


def get_finmind_token():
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


# ===== 股票清單（用來搜尋名稱）=====
@st.cache_data(ttl=86400)  # 股票清單一天更新一次就夠了
def load_stock_list():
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


stock_list = load_stock_list()

# ===== 側邊欄：查詢條件 =====
with st.sidebar:
    st.header("查詢設定")

    if stock_list is not None:
        labels = stock_list["label"].tolist()
        matches = stock_list.index[stock_list["stock_id"] == "2330"]
        default_idx = int(matches[0]) if len(matches) > 0 else 0
        selected = st.selectbox(
            "搜尋股票（代號或名稱）",
            labels,
            index=default_idx,
            help="點一下選單後直接打字，可輸入代號或名稱中的幾個字，例如「積電」、「聯發」、「2454」",
        )
        row = stock_list[stock_list["label"] == selected].iloc[0]
        code = row["stock_id"]
        name = row["stock_name"]
        first_suffix = ".TW" if row["type"] == "twse" else ".TWO"
    else:
        # 取不到清單時的備案：改回手動輸入代號
        st.warning("暫時取不到股票清單，請直接輸入代號。")
        code = st.text_input("股票代號（上市／上櫃）", "2330").strip()
        name = ""
        first_suffix = ".TW"

    period_label = st.selectbox(
        "查詢期間", ["1 個月", "3 個月", "6 個月", "1 年", "2 年", "5 年"], index=2
    )

period_map = {
    "1 個月": "1mo", "3 個月": "3mo", "6 個月": "6mo",
    "1 年": "1y", "2 年": "2y", "5 年": "5y",
}


# ===== 抓股價：先試清單上記載的市場，找不到再試另一個 =====
@st.cache_data(ttl=3600)
def load_data(code, period, first_suffix=".TW"):
    suffixes = [".TW", ".TWO"] if first_suffix == ".TW" else [".TWO", ".TW"]
    for suffix in suffixes:
        df = yf.Ticker(f"{code}{suffix}").history(period=period)
        if not df.empty:
            return df, suffix
    return None, None


df, suffix = load_data(code, period_map[period_label], first_suffix)

if df is None:
    st.error(f"找不到「{code}」的股價資料，請確認股票代號是否正確。")
    st.stop()

market = "上市" if suffix == ".TW" else "上櫃"
st.subheader(f"{code} {name}（{market}）")

# ===== 計算指標 =====
df["MA5"] = df["Close"].rolling(5).mean()    # 週線
df["MA20"] = df["Close"].rolling(20).mean()  # 月線
df["MA60"] = df["Close"].rolling(60).mean()  # 季線

latest = df["Close"].iloc[-1]
prev = df["Close"].iloc[-2]
change = latest - prev
pct = change / prev * 100

# ===== 重點數字 =====
col1, col2, col3, col4 = st.columns(4)
col1.metric(
    "最新收盤價", f"{latest:.1f}", f"{change:+.1f} ({pct:+.2f}%)",
    delta_color="inverse",  # 台股習慣：漲紅跌綠
)
col2.metric("期間最高", f"{df['High'].max():.1f}")
col3.metric("期間最低", f"{df['Low'].min():.1f}")
col4.metric("最新成交量（張）", f"{df['Volume'].iloc[-1] / 1000:,.0f}")

# ===== K 線圖 + 成交量 =====
dates = df.index.strftime("%Y-%m-%d")  # 日期轉成文字，才能跳過假日空白

fig = make_subplots(
    rows=2, cols=1, shared_xaxes=True,
    row_heights=[0.7, 0.3], vertical_spacing=0.03,
)

# 上半部：K 線
fig.add_trace(
    go.Candlestick(
        x=dates,
        open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
        name="K線",
        increasing_line_color="red", increasing_fillcolor="red",
        decreasing_line_color="green", decreasing_fillcolor="green",
    ),
    row=1, col=1,
)

# 上半部：均線
for ma, color in [("MA5", "orange"), ("MA20", "deepskyblue"), ("MA60", "violet")]:
    fig.add_trace(
        go.Scatter(x=dates, y=df[ma], name=ma, line=dict(color=color, width=1.3)),
        row=1, col=1,
    )

# 下半部：成交量（收盤 >= 開盤為紅，否則為綠）
vol_colors = ["red" if c >= o else "green" for o, c in zip(df["Open"], df["Close"])]
fig.add_trace(
    go.Bar(x=dates, y=df["Volume"] / 1000, name="成交量（張）", marker_color=vol_colors),
    row=2, col=1,
)

fig.update_layout(
    height=650,
    xaxis_rangeslider_visible=False,
    hovermode="x unified",
    legend=dict(orientation="h", y=1.05, x=0),
    margin=dict(l=10, r=10, t=40, b=10),
)
fig.update_xaxes(type="category", nticks=10)

st.plotly_chart(fig)

# ===== 原始資料（可展開）=====
with st.expander("查看最近 20 筆原始資料"):
    st.dataframe(df.tail(20))


# ===== 三大法人買賣超（資料來源：FinMind）=====
@st.cache_data(ttl=3600)
def load_institutional(code, start_date):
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

    # 整理成「每天一列、每個法人一欄」的表格
    table = raw.pivot_table(index="date", columns="group", values="net", aggfunc="sum").fillna(0)
    for col in ["外資", "投信", "自營商"]:
        if col not in table.columns:
            table[col] = 0
    table = table[["外資", "投信", "自營商"]]
    table["合計"] = table.sum(axis=1)
    return table


st.subheader("三大法人買賣超（張）")
start_date = df.index[0].strftime("%Y-%m-%d")
inst = load_institutional(code, start_date)

if inst is None:
    st.warning("暫時取不到三大法人資料（可能是查詢次數達上限），請稍後再試。")
else:
    # 近 5 個交易日累計
    last5 = inst.tail(5).sum()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("外資 近5日", f"{last5['外資']:+,.0f}")
    c2.metric("投信 近5日", f"{last5['投信']:+,.0f}")
    c3.metric("自營商 近5日", f"{last5['自營商']:+,.0f}")
    c4.metric("合計 近5日", f"{last5['合計']:+,.0f}")

    # 每日買賣超長條圖（正數往上、負數往下）
    fig2 = go.Figure()
    for col, color in [("外資", "#4C9BE8"), ("投信", "#F2A93B"), ("自營商", "#9B7FD1")]:
        fig2.add_trace(go.Bar(x=inst.index, y=inst[col], name=col, marker_color=color))
    fig2.update_layout(
        barmode="relative",
        height=350,
        hovermode="x unified",
        legend=dict(orientation="h", y=1.1, x=0),
        margin=dict(l=10, r=10, t=40, b=10),
    )
    fig2.update_xaxes(type="category", nticks=10)
    st.plotly_chart(fig2)

    with st.expander("查看三大法人每日明細"):
        st.dataframe(inst.sort_index(ascending=False).round(0))


# ===== 基本面：月營收、EPS、毛利率（資料來源：FinMind）=====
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


st.subheader("基本面")
fund_start = (pd.Timestamp.today() - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
tab1, tab2 = st.tabs(["📊 月營收", "💰 EPS 與毛利率"])

# ----- 分頁 1：月營收 -----
with tab1:
    raw_rev = finmind_get("TaiwanStockMonthRevenue", code, fund_start)
    if raw_rev is None:
        st.warning("暫時取不到月營收資料，請稍後再試。")
    else:
        rev = prepare_month_revenue(raw_rev)
        latest_r = rev.iloc[-1]

        c1, c2 = st.columns(2)
        c1.metric(f"最新月營收（{latest_r['label']}）", f"{latest_r['revenue_e8']:,.2f} 億")
        yoy_text = f"{latest_r['yoy']:+.1f}%" if pd.notna(latest_r["yoy"]) else "—"
        c2.metric("年增率（YoY）", yoy_text)

        show = rev.tail(24)  # 只畫最近 24 個月
        fig3 = make_subplots(specs=[[{"secondary_y": True}]])  # 左右兩個 Y 軸
        fig3.add_trace(
            go.Bar(x=show["label"], y=show["revenue_e8"], name="月營收（億）",
                   marker_color="#4C9BE8"),
            secondary_y=False,
        )
        fig3.add_trace(
            go.Scatter(x=show["label"], y=show["yoy"], name="年增率（%）",
                       mode="lines+markers", line=dict(color="#F2A93B")),
            secondary_y=True,
        )
        fig3.update_layout(
            height=380, hovermode="x unified",
            legend=dict(orientation="h", y=1.12, x=0),
            margin=dict(l=10, r=10, t=40, b=10),
        )
        fig3.update_xaxes(type="category")
        fig3.update_yaxes(title_text="億元", secondary_y=False)
        fig3.update_yaxes(title_text="%", secondary_y=True, showgrid=False)
        st.plotly_chart(fig3)

# ----- 分頁 2：EPS 與毛利率 -----
with tab2:
    raw_fs = finmind_get("TaiwanStockFinancialStatements", code, fund_start)
    if raw_fs is None:
        st.warning("暫時取不到財報資料，請稍後再試。")
    else:
        q = prepare_quarterly(raw_fs)
        col_a, col_b = st.columns(2)

        with col_a:
            st.markdown("**每季 EPS（元）**")
            eps = q["EPS"].astype(float)
            fig4 = go.Figure(
                go.Bar(
                    x=q.index, y=eps,
                    marker_color=["red" if v >= 0 else "green" for v in eps.fillna(0)],
                    text=eps.round(2), textposition="outside",
                )
            )
            fig4.update_layout(height=350, margin=dict(l=10, r=10, t=20, b=10))
            fig4.update_xaxes(type="category")
            st.plotly_chart(fig4)

        with col_b:
            st.markdown("**每季毛利率（%）**")
            if "毛利率" in q.columns:
                fig5 = go.Figure(
                    go.Scatter(
                        x=q.index, y=q["毛利率"], mode="lines+markers+text",
                        text=q["毛利率"].round(1), textposition="top center",
                        line=dict(color="#F2A93B"),
                    )
                )
                fig5.update_layout(height=350, margin=dict(l=10, r=10, t=20, b=10))
                fig5.update_xaxes(type="category")
                st.plotly_chart(fig5)
            else:
                st.info("這家公司沒有毛利率資料（例如金融股的財報格式不同）。")

                