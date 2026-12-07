"""類股資金動向頁：上市各類股的資金流入／流出、三大法人類股買賣超、類股內個股資金流向"""
import pandas as pd
import streamlit as st

from utils.charts import (
    sector_flow_bar,
    sector_institutional_chart,
    sector_share_trend,
    sector_treemap,
    stock_flow_bar,
    stock_treemap,
)
from utils.data import (
    compute_inst_by_stock,
    compute_sector_flow,
    compute_stock_flow,
    load_inst_history,
    load_sector_history,
    load_stock_history,
    load_twse_industry_map,
    summarize_inst_by_sector,
)

st.title("🔥 類股資金動向")
st.caption("資料來源：臺灣證券交易所（目前僅含上市股票）。僅供學習與資料分析參考，不構成任何投資建議。")

with st.sidebar:
    st.header("分析設定")
    n_days = st.selectbox(
        "比較基準：前幾個交易日的平均",
        [5, 10, 20],
        index=0,
        help="把最新一天的成交金額，和前 N 個交易日的平均相比",
    )

with st.expander("📖 怎麼看這一頁？"):
    st.markdown(
        f"""
- **成交金額占比**：某類股當天的成交金額，占全部上市類股成交金額的百分比，代表市場的錢集中在哪裡交易。
- **占比變化**：最新一天的占比，減去前 {n_days} 個交易日的平均占比，單位是「百分點」。
  - **正數（紅色）**：交易熱度比平常高，資金相對**流入**
  - **負數（綠色）**：交易熱度比平常低，資金相對**流出**
- 成交金額包含買進和賣出，占比變大代表「交易變熱絡」，不一定代表上漲，可搭配漲跌和法人買賣超一起看。
- **三大法人類股買賣超**：證交所公布的是買賣超「股數」，這裡用當天收盤價換算成金額，所以是**估算值**。
"""
    )

# ===== 1. 類股成交資料 =====
with st.spinner("正在向證交所取得類股資料，第一次載入約需數十秒⋯"):
    try:
        hist, source = load_sector_history(n_days)
    except Exception as e:
        st.error("無法從證交所取得資料。可能是證交所暫時限制查詢，或雲端伺服器的連線被阻擋，請稍後再試。")
        st.caption(f"錯誤訊息：{e}")
        st.stop()

if hist is None or hist["date"].nunique() < 2:
    st.warning("目前資料不足，請稍後再試。")
    st.stop()

flow, latest_date, share_trend = compute_sector_flow(hist)
sector_names = flow["類股"].tolist()

st.subheader(f"資料日期：{latest_date:%Y-%m-%d}")
st.caption(f"資料取得方式：{source}")
top_in = flow.loc[flow["占比變化"].idxmax()]
top_out = flow.loc[flow["占比變化"].idxmin()]

c1, c2, c3 = st.columns(3)
c1.metric("上市類股總成交金額", f"{flow['成交金額(億)'].sum():,.0f} 億")
c2.metric(
    "資金流入最多", top_in["類股"], f"{top_in['占比變化']:+.2f} 個百分點",
    delta_color="inverse",  # 台股習慣：紅色代表正數
)
c3.metric(
    "資金流出最多", top_out["類股"], f"{top_out['占比變化']:+.2f} 個百分點",
    delta_color="inverse",
)

st.subheader("類股熱力圖")
st.caption("方塊大小＝成交金額，顏色＝資金流入（紅）／流出（綠）。點電子或傳產與金融可以放大，點最上方可返回。")
st.plotly_chart(sector_treemap(flow))

col_a, col_b = st.columns(2)
with col_a:
    st.subheader("資金流入／流出排行")
    st.plotly_chart(sector_flow_bar(flow))
with col_b:
    st.subheader("成交金額占比走勢")
    top5 = flow.sort_values("占比", ascending=False)["類股"].head(5).tolist()
    sectors = st.multiselect("選擇類股", sector_names, default=top5)
    if sectors:
        st.plotly_chart(sector_share_trend(share_trend, sectors))
    else:
        st.info("請至少選擇一個類股。")

with st.expander("查看各類股明細"):
    table = flow[["類股", "族群", "成交金額(億)", "占比", "平均占比", "占比變化", "漲跌點數"]]
    st.dataframe(table.sort_values("占比變化", ascending=False).round(2), hide_index=True)

# ===== 2. 個股資料（後面兩個區塊共用）=====
with st.spinner("正在向證交所取得個股收盤行情與法人資料，第一次載入約需數十秒⋯"):
    try:
        trade_dates = hist["date"].unique()
        stock_hist = load_stock_history(trade_dates)
        industry_map = load_twse_industry_map()
        inst_hist = load_inst_history(trade_dates)
    except Exception as e:
        st.error("無法取得個股或法人資料，請稍後再試。")
        st.caption(f"錯誤訊息：{e}")
        st.stop()

if stock_hist is None or industry_map is None or stock_hist["date"].nunique() < 2:
    st.warning("暫時取不到個股資料，請稍後再試。")
    st.stop()

inst_stocks = None
if inst_hist is not None:
    inst_stocks = compute_inst_by_stock(inst_hist, stock_hist, industry_map, sector_names)

# ===== 3. 三大法人類股買賣超 =====
st.divider()
st.subheader("🏦 三大法人類股買賣超（估算）")

if inst_stocks is None or inst_stocks.empty:
    st.warning("暫時取不到三大法人資料。法人資料約在收盤後下午 3 點起陸續公布，請稍後再試。")
else:
    inst_dates = sorted(pd.to_datetime(inst_stocks["date"].unique()))
    latest_inst = inst_dates[-1]
    view = st.radio(
        "統計範圍",
        [f"最新一天（{latest_inst:%m-%d}）", f"近 {len(inst_dates)} 個交易日累計"],
        horizontal=True,
    )
    summary = summarize_inst_by_sector(inst_stocks, latest_only=view.startswith("最新"))

    top_buy = summary.loc[summary["合計"].idxmax()]
    top_sell = summary.loc[summary["合計"].idxmin()]
    i1, i2, i3 = st.columns(3)
    i1.metric("法人合計買賣超", f"{summary['合計'].sum():+,.1f} 億")
    i2.metric("法人買超最多", top_buy["類股"], f"{top_buy['合計']:+,.1f} 億", delta_color="inverse")
    i3.metric("法人賣超最多", top_sell["類股"], f"{top_sell['合計']:+,.1f} 億", delta_color="inverse")

    if latest_inst < latest_date:
        st.caption(f"⚠️ {latest_date:%m-%d} 的法人資料尚未公布，目前顯示到 {latest_inst:%m-%d}。")
    st.plotly_chart(sector_institutional_chart(summary))

# ===== 4. 類股內個股資金流向 =====
st.divider()
st.subheader("🔍 類股內個股資金流向")
st.caption("選一個類股，看資金集中在哪些個股。顏色＝成交金額和前幾日平均相比的增減（紅：增加、綠：減少）。")

sector_options = flow.sort_values("占比變化", ascending=False)["類股"].tolist()
chosen = st.selectbox("選擇類股（依資金流入排序）", sector_options, index=0)

stocks = compute_stock_flow(stock_hist, industry_map, sector_names)
sector_stocks = stocks[stocks["類股"] == chosen]

if sector_stocks.empty:
    st.info(f"找不到「{chosen}」類股的個股資料。")
    st.stop()

s1, s2, s3 = st.columns(3)
s1.metric("類股內股票數", f"{len(sector_stocks)} 檔")
s2.metric("成交金額合計", f"{sector_stocks['成交金額(億)'].sum():,.0f} 億")
s3.metric(
    "和前幾日平均相比",
    f"{sector_stocks['資金增減(億)'].sum():+,.1f} 億",
    delta_color="off",
)

col_c, col_d = st.columns([3, 2])
with col_c:
    st.markdown("**個股熱力圖**（成交金額前 40 名）")
    st.plotly_chart(stock_treemap(sector_stocks))
with col_d:
    st.markdown("**資金增加／減少最多的個股**")
    st.plotly_chart(stock_flow_bar(sector_stocks))

with st.expander(f"查看「{chosen}」全部個股明細"):
    detail = sector_stocks.copy()
    cols = ["代號", "名稱", "收盤價", "漲跌幅(%)", "成交金額(億)", "資金增減(億)", "量能變化(%)"]
    if inst_stocks is not None and not inst_stocks.empty:
        latest_inst_rows = inst_stocks[inst_stocks["date"] == inst_stocks["date"].max()]
        inst_cols = latest_inst_rows[["代號", "外資", "投信", "自營商"]].rename(
            columns={"外資": "外資(億)", "投信": "投信(億)", "自營商": "自營商(億)"}
        )
        detail = detail.merge(inst_cols, on="代號", how="left")
        cols += ["外資(億)", "投信(億)", "自營商(億)"]
    st.dataframe(
        detail[cols].sort_values("成交金額(億)", ascending=False).round(2),
        hide_index=True,
    )
