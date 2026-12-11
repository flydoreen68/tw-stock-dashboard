"""首頁：平台介紹與功能入口"""
import streamlit as st

st.title("📈 台股分析平台")
st.caption("本平台僅供學習與資料分析參考，不構成任何投資建議。")

st.markdown(
    "整合**技術面、籌碼面、基本面**資料的台股分析工具，"
    "以 Python + Streamlit 開發。從左側選單或下方入口進入各功能頁面。"
)

with st.container(border=True):
    st.subheader("🧭 每日盤勢")
    st.markdown(
        "大盤、費半、匯率、外資買賣超、融資、期貨籌碼、散戶多空比、VIX、貪婪恐慌與**景氣燈號**一頁看完，"
        "並換算成**盤勢分數與持股上限**（門檻可自行調整）"
    )
    st.page_link("views/market.py", label="前往每日盤勢", icon="➡️")

col1, col2 = st.columns(2)

with col1:
    with st.container(border=True):
        st.subheader("📈 個股分析")
        st.markdown(
            "- 用代號或名稱關鍵字搜尋股票\n"
            "- K 線圖、均線、成交量\n"
            "- 三大法人買賣超\n"
            "- 月營收、EPS、毛利率"
        )
        st.page_link("views/stock.py", label="前往個股分析", icon="➡️")

with col2:
    with st.container(border=True):
        st.subheader("🔥 類股資金動向")
        st.markdown(
            "- 類股熱力圖：資金流入／流出\n"
            "- 三大法人類股買賣超\n"
            "- 類股內個股資金流向"
        )
        st.page_link("views/sector.py", label="前往類股資金動向", icon="➡️")

st.divider()
st.markdown(
    "**資料來源**：Yahoo Finance（股價、指數）、FinMind（股票清單、三大法人、月營收、財報、匯率、融資、期貨籌碼）、"
    "臺灣證券交易所（類股成交量值、個股收盤行情、三大法人買賣超）、臺灣期貨交易所（選擇權賣買權比）"
)
