"""台股分析平台：程式進入點，負責頁面設定與導覽選單"""
import streamlit as st

st.set_page_config(page_title="台股分析平台", page_icon="📈", layout="wide")

pages = [
    st.Page("views/home.py", title="首頁", icon="🏠", default=True),
    st.Page("views/market.py", title="每日盤勢", icon="🧭"),
    st.Page("views/stock.py", title="個股分析", icon="📈"),
    st.Page("views/sector.py", title="類股資金動向", icon="🔥"),
    st.Page("views/news.py", title="每日重點新聞", icon="📰"),
]

pg = st.navigation(pages)
pg.run()
