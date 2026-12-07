"""個股分析頁：搜尋股票，顯示技術面、籌碼面、基本面"""
import pandas as pd
import streamlit as st

from utils.data import (
    add_moving_averages,
    finmind_get,
    load_institutional,
    load_price,
    load_stock_list,
    prepare_month_revenue,
    prepare_quarterly,
)
from utils.charts import (
    eps_chart,
    institutional_chart,
    kline_chart,
    margin_chart,
    revenue_chart,
)

st.title("📈 個股分析")
st.caption("本工具僅供學習與資料分析參考，不構成任何投資建議。")

# ===== 側邊欄：查詢條件 =====
stock_list = load_stock_list()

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

# ===== 股價 =====
df, suffix = load_price(code, period_map[period_label], first_suffix)
if df is None:
    st.error(f"找不到「{code}」的股價資料，請確認股票代號是否正確。")
    st.stop()

df = add_moving_averages(df)
market = "上市" if suffix == ".TW" else "上櫃"
st.subheader(f"{code} {name}（{market}）")

latest = df["Close"].iloc[-1]
prev = df["Close"].iloc[-2]
change = latest - prev
pct = change / prev * 100

col1, col2, col3, col4 = st.columns(4)
col1.metric(
    "最新收盤價", f"{latest:.1f}", f"{change:+.1f} ({pct:+.2f}%)",
    delta_color="inverse",  # 台股習慣：漲紅跌綠
)
col2.metric("期間最高", f"{df['High'].max():.1f}")
col3.metric("期間最低", f"{df['Low'].min():.1f}")
col4.metric("最新成交量（張）", f"{df['Volume'].iloc[-1] / 1000:,.0f}")

st.plotly_chart(kline_chart(df))

with st.expander("查看最近 20 筆原始資料"):
    st.dataframe(df.tail(20))

# ===== 三大法人 =====
st.subheader("三大法人買賣超（張）")
inst = load_institutional(code, df.index[0].strftime("%Y-%m-%d"))

if inst is None:
    st.warning("暫時取不到三大法人資料（可能是查詢次數達上限），請稍後再試。")
else:
    last5 = inst.tail(5).sum()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("外資 近5日", f"{last5['外資']:+,.0f}")
    c2.metric("投信 近5日", f"{last5['投信']:+,.0f}")
    c3.metric("自營商 近5日", f"{last5['自營商']:+,.0f}")
    c4.metric("合計 近5日", f"{last5['合計']:+,.0f}")

    st.plotly_chart(institutional_chart(inst))

    with st.expander("查看三大法人每日明細"):
        st.dataframe(inst.sort_index(ascending=False).round(0))

# ===== 基本面 =====
st.subheader("基本面")
fund_start = (pd.Timestamp.today() - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
tab1, tab2 = st.tabs(["📊 月營收", "💰 EPS 與毛利率"])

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

        st.plotly_chart(revenue_chart(rev.tail(24)))  # 只畫最近 24 個月

with tab2:
    raw_fs = finmind_get("TaiwanStockFinancialStatements", code, fund_start)
    if raw_fs is None:
        st.warning("暫時取不到財報資料，請稍後再試。")
    else:
        q = prepare_quarterly(raw_fs)
        col_a, col_b = st.columns(2)

        with col_a:
            st.markdown("**每季 EPS（元）**")
            st.plotly_chart(eps_chart(q))

        with col_b:
            st.markdown("**每季毛利率（%）**")
            if "毛利率" in q.columns:
                st.plotly_chart(margin_chart(q))
            else:
                st.info("這家公司沒有毛利率資料（例如金融股的財報格式不同）。")
