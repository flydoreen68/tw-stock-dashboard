"""類股資金動向頁：上市各類股的成交金額占比與資金流入／流出"""
import streamlit as st

from utils.charts import sector_flow_bar, sector_share_trend, sector_treemap
from utils.data import compute_sector_flow, load_sector_history

st.title("🔥 類股資金動向")
st.caption("資料來源：臺灣證券交易所（目前僅含上市類股）。僅供學習與資料分析參考，不構成任何投資建議。")

with st.sidebar:
    st.header("分析設定")
    n_days = st.selectbox(
        "比較基準：前幾個交易日的平均",
        [5, 10, 20],
        index=0,
        help="把最新一天的成交金額占比，和前 N 個交易日的平均占比相比",
    )

with st.expander("📖 怎麼看這一頁？"):
    st.markdown(
        f"""
- **成交金額占比**：某類股當天的成交金額，占全部上市類股成交金額的百分比，代表市場的錢集中在哪裡交易。
- **占比變化**：最新一天的占比，減去前 {n_days} 個交易日的平均占比，單位是「百分點」。
  - **正數（紅色）**：交易熱度比平常高，資金相對**流入**
  - **負數（綠色）**：交易熱度比平常低，資金相對**流出**
- 成交金額包含買進和賣出，占比變大代表「交易變熱絡」，不一定代表上漲，可搭配漲跌點數一起看。
"""
    )

# ===== 取得資料 =====
with st.spinner("正在向證交所取得類股資料，第一次載入約需數十秒⋯"):
    try:
        hist = load_sector_history(n_days)
    except Exception as e:
        st.error("無法從證交所取得資料。可能是證交所暫時限制查詢，或雲端伺服器的連線被阻擋，請稍後再試。")
        st.caption(f"錯誤訊息：{e}")
        st.stop()

if hist is None or hist["date"].nunique() < 2:
    st.warning("目前資料不足，請稍後再試。")
    st.stop()

flow, latest_date, share_trend = compute_sector_flow(hist)

# ===== 重點數字 =====
st.subheader(f"資料日期：{latest_date:%Y-%m-%d}")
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

# ===== 熱力圖 =====
st.subheader("類股熱力圖")
st.caption("方塊大小＝成交金額，顏色＝資金流入（紅）／流出（綠）。點電子或傳產與金融可以放大，點最上方可返回。")
st.plotly_chart(sector_treemap(flow))

# ===== 排行與趨勢 =====
col_a, col_b = st.columns([1, 1])

with col_a:
    st.subheader("資金流入／流出排行")
    st.plotly_chart(sector_flow_bar(flow))

with col_b:
    st.subheader("成交金額占比走勢")
    top5 = flow.sort_values("占比", ascending=False)["類股"].head(5).tolist()
    sectors = st.multiselect("選擇類股", flow["類股"].tolist(), default=top5)
    if sectors:
        st.plotly_chart(sector_share_trend(share_trend, sectors))
    else:
        st.info("請至少選擇一個類股。")

# ===== 明細表 =====
with st.expander("查看各類股明細"):
    table = flow[["類股", "族群", "成交金額(億)", "占比", "平均占比", "占比變化", "漲跌點數"]]
    st.dataframe(
        table.sort_values("占比變化", ascending=False).round(2),
        hide_index=True,
    )
