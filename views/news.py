"""每日重點新聞頁：先看 AI 整理的重點，需要時再展開各標的的新聞連結（外文標題附中文翻譯）"""
import streamlit as st

from utils import news


@st.cache_data(ttl=3600)
def load_data():
    return news.read_news(), news.read_status(), news.read_summary()


st.title("📰 每日重點新聞")
st.caption("每天自動從 data/news_sites.txt 列出的網站抓取，篩選 data/news_watchlist.txt 裡的標的，"
           "再由 AI（Gemini）依新聞標題整理重點。AI 摘要可能有誤，重要資訊請點開原文確認。"
           "僅供學習與資料分析參考，不構成任何投資建議。")

def secret(name):
    try:
        return st.secrets.get(name, "")
    except Exception:  # 本機沒有 secrets.toml 時
        return ""


# ===== 最後更新時間 & 立即更新按鈕 =====
col_time, col_btn = st.columns([3, 1])
mins = news.minutes_since_update()
with col_time:
    if mins is None:
        st.markdown("**最後更新：** 尚無資料")
    else:
        ago = f"{int(mins)} 分鐘前" if mins < 60 else f"{mins / 60:.1f} 小時前"
        st.markdown(f"**最後更新：** {news.last_update():%Y-%m-%d %H:%M}（{ago}）")
with col_btn:
    clicked = st.button("🔄 立即更新", use_container_width=True)

if clicked:
    if mins is not None and mins < news.MIN_REFRESH_MINUTES:
        st.warning(f"{int(mins)} 分鐘前才更新過，請 {news.MIN_REFRESH_MINUTES} 分鐘後再試，"
                   "避免太頻繁被新聞網站封鎖。")
    else:
        with st.spinner("正在抓取各網站新聞並請 AI 整理重點，約需 1 分鐘…"):
            count, _ = news.run_update(secret("GEMINI_API_KEY"), secret("GEMINI_MODEL"))
        st.cache_data.clear()  # 清掉快取，讓頁面讀到剛存好的新資料
        st.session_state["news_msg"] = f"更新完成，今天累計 {count} 則相關新聞"
        st.rerun()
if "news_msg" in st.session_state:  # 重新整理頁面後顯示一次更新結果
    st.success(st.session_state.pop("news_msg"))

df, status, summary = load_data()
if df is None or df.empty:
    st.info("還沒有新聞資料。按右上角「🔄 立即更新」，或等 GitHub Actions 每日自動更新。")
    st.stop()

# ===== 側邊欄：選日期、選標的 =====
with st.sidebar:
    st.header("篩選")
    dates = sorted(df["日期"].unique(), reverse=True)
    day = st.selectbox("日期", dates)
    # 依 news_watchlist.txt 的順序排列（大盤在最前面），清單裡已刪掉的舊標的放最後
    order = list(news.load_watchlist())
    found = set(df["標的"])
    targets = [t for t in order if t in found] + sorted(found - set(order))
    chosen = st.multiselect("標的", targets, default=targets)

today = df[(df["日期"] == day) & (df["標的"].isin(chosen))]
points = {}
if summary is not None:
    points = dict(summary.loc[summary["日期"] == day, ["標的", "摘要"]].values)

# ===== 今日整體重點 =====
st.subheader(f"{day}　今日重點")
if points.get(news.OVERALL):
    st.info(points[news.OVERALL])
else:
    st.caption("這一天沒有 AI 摘要（可能沒有設定 GEMINI_API_KEY，或當天呼叫失敗）。")

# ===== 各標的：先看重點，需要再展開新聞 =====
st.subheader(f"各標的重點（共 {today['標題'].nunique()} 則新聞）")
for target in chosen:
    items = today[today["標的"] == target]
    st.markdown(f"#### {target}")
    if items.empty:
        st.caption("今天沒有相關新聞")
        continue
    if points.get(target):
        st.markdown(points[target])
    with st.expander(f"查看 {len(items)} 則新聞"):
        for _, n in items.iterrows():
            title = n["中文標題"] or n["標題"]
            extra = f"（另見：{n['其他來源']}）" if n["其他來源"] else ""
            st.markdown(f"- [{title}]({n['網址']}) — {n['來源']}{extra}")
            if n["中文標題"]:
                st.caption(f"　原文：{n['標題']}")

if status is not None:
    with st.expander("各網站抓取狀況"):
        st.caption("連結數為 0 通常代表網站用 JavaScript 動態載入，或擋掉了程式的請求。")
        st.dataframe(status, hide_index=True, use_container_width=True)
