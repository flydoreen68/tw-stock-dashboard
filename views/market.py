"""每日盤勢頁：大盤、資金、期貨籌碼、情緒與景氣燈號，一頁看完，並算出盤勢分數與持股上限"""
import copy
import html

import pandas as pd
import streamlit as st

from utils import market

UP = "#d64545"    # 台股習慣：漲紅
DOWN = "#1f8a4c"  # 跌綠
LINE = "#4C9BE8"


@st.cache_data(ttl=3600)
def load_data():
    return market.read_history(), market.read_light()


cfg = market.load_config()
st.title("🧭 每日盤勢")
st.caption("每個交易日晚上自動更新。僅供學習與資料分析參考，不構成任何投資建議。")

hist, light = load_data()
demo = hist is None
if demo:
    hist, light = market.demo_history()
    st.warning("還沒有每日自動更新的資料，以下是**模擬資料**，只用來預覽版面。")

# ===== 側邊欄：顯示設定與門檻（預設值來自 market_config.yaml，這裡改只影響目前畫面）=====
with st.sidebar:
    st.header("顯示設定")
    font = st.slider("字體大小", 12, 22, int(cfg["顯示"]["字體大小"]))
    n_days = st.select_slider("走勢圖天數", [20, 60, 120, 240], value=int(cfg["顯示"]["走勢天數"]))
    live = copy.deepcopy(cfg)
    with st.expander("調整盤勢分數門檻"):
        st.caption("預設值寫在 market_config.yaml，這裡的修改只影響目前畫面。")
        for section in ("盤勢分數", "擴充指標"):
            st.markdown(f"**{section}**")
            for key, value in cfg[section].items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    live[section][key] = st.number_input(
                        key.replace("_", " "), value=value, key=f"{section}.{key}",
                        step=1.0 if isinstance(value, float) else 1,
                    )

sig = market.compute_signals(hist, live)
asof = hist.index.max()

with st.expander("📖 怎麼看這一頁？"):
    st.markdown(
        """
- **盤勢分數（0～6）**：大盤與費半是否在年線之上、外資與匯率是否大幅撤出、融資是否過熱，
  再加上匯率資金流向、外資期貨空單、散戶多空比、恐慌指數等擴充指標的加減分。
- **持股上限**：分數越高，建議的股票部位上限越高；指數跌破年線且年線下彎時觸發「一票否決」。
- 每個方塊下方的小標籤是該指標對分數的貢獻：**紅色加分（偏多）、綠色扣分（偏空）**。
- **散戶多空比、貪婪恐慌**是反向指標：散戶越偏多、市場越貪婪，反而越要小心。
- **景氣燈號**每月公布一次，約落後一個月，只顯示、不計入分數。
"""
    )


# ===== 方塊 =====
def spark(s, w=200, h=34):
    s = s.dropna()
    if len(s) < 2:
        return ""
    lo, hi = s.min(), s.max()
    rng = (hi - lo) or 1
    y = lambda v: h - 3 - (v - lo) / rng * (h - 6)  # noqa: E731
    pts = " ".join(f"{i / (len(s) - 1) * w:.1f},{y(v):.1f}" for i, v in enumerate(s))
    zero = f"<line x1='0' x2='{w}' y1='{y(0):.1f}' y2='{y(0):.1f}' class='zero'/>" if lo < 0 < hi else ""
    return (f"<svg viewBox='0 0 {w} {h}' preserveAspectRatio='none' class='spark'>{zero}"
            f"<polyline points='{pts}' fill='none' stroke='{LINE}' stroke-width='1.6'/></svg>")


def chip(p):
    cls = "pos" if p > 0 else ("neg" if p < 0 else "neu")
    return f"<span class='chip {cls}'>{p:+d}</span>" if p else "<span class='chip neu'>0</span>"


rules = {}
for key, name, p, note in sig["items"] + sig["adj"]:
    rules.setdefault(key, []).append((name, p, note))


def rule_rows(key):
    return "".join(f"<div class='rule'>{chip(p)}<span>{html.escape(n)}</span>"
                   f"<span class='note'>{html.escape(t)}</span></div>" for n, p, t in rules.get(key, []))


def tile(title, col, fmt, sub, dfmt=None, unit="", pct=False):
    s = hist[col].dropna() if col in hist else pd.Series(dtype=float)
    if s.empty:
        return (f"<section class='tile'><div class='t'>{title}</div><div class='v'>—</div>"
                f"<div class='miss'>暫時沒有資料</div></section>")
    delta = ""
    if dfmt and len(s) > 1:
        d = s.iloc[-1] - s.iloc[-2]
        color = UP if d > 0 else (DOWN if d < 0 else "inherit")
        txt = dfmt.format(d) + unit + (f"（{d / s.iloc[-2] * 100:+.2f}%）" if pct else "")
        delta = f"<span class='delta' style='color:{color}'>{txt}</span>"
    stale = "" if s.index[-1] >= asof else f"<span class='stale'>（{s.index[-1]:%m/%d}）</span>"
    return (f"<section class='tile'><div class='t'>{title}{stale}</div>"
            f"<div class='v'>{fmt.format(s.iloc[-1])}{delta}</div><div class='sub'>{sub}</div>"
            f"{spark(s.iloc[-n_days:])}{rule_rows(col)}</section>")


fn = hist["外資買賣超_億"].dropna() if "外資買賣超_億" in hist else pd.Series(dtype=float)
tiles = [
    tile("加權指數", "加權指數", "{:,.0f}", "收盤", "{:+,.0f}", pct=True),
    tile("費城半導體", "費半", "{:,.0f}", "美股前一晚收盤", "{:+,.0f}", pct=True),
    tile("美元／台幣", "美元台幣", "{:.3f}", "數字上升＝台幣貶值", "{:+.3f}"),
    tile("外資現貨買賣超", "外資買賣超_億", "{:+,.0f} 億",
         f"近 5 日合計 {fn.iloc[-5:].sum():+,.0f} 億" if len(fn) else ""),
    tile("融資餘額", "融資餘額_億", "{:,.0f} 億", "上市融資金額", "{:+,.0f}", " 億"),
    tile("外資台指期淨未平倉", "外資台指期淨未平倉_口", "{:+,.0f} 口", "負數＝淨空單", "{:+,.0f}", " 口"),
    tile("散戶小台多空比", "散戶小台多空比_百分比", "{:+.1f}%", "反向指標：越偏多越要小心", "{:+.1f}", " 點"),
    tile("選擇權 P/C 未平倉比", "PC未平倉比_百分比", "{:.1f}%", "高＝避險需求多", "{:+.1f}", " 點"),
    tile("美國 VIX", "美國VIX", "{:.1f}", "全球恐慌程度（美股前一晚）", "{:+.1f}"),
]

fg = sig["fear_greed"]
if fg is not None and not fg.dropna().empty:
    tiles.append(
        f"<section class='tile'><div class='t'>貪婪恐慌指數（自建）</div>"
        f"<div class='v'>{fg.dropna().iloc[-1]:.0f}<span class='unit'> / 100</span></div>"
        f"<div class='sub'>0 極度恐懼・100 極度貪婪</div>{spark(fg.iloc[-n_days:])}{rule_rows('貪婪恐慌')}</section>"
    )

if light is not None and len(light):
    score = int(light.iloc[-1])
    name, color = market.light_of(score)
    dots = "".join(f"<span class='dot' title='{d:%Y-%m}：{int(v)} 分' style='background:{market.light_of(v)[1]}'></span>"
                   for d, v in light.iloc[-12:].items())
    tiles.append(
        f"<section class='tile'><div class='t'>景氣對策信號（國發會）</div>"
        f"<div class='v'><span class='lamp' style='background:{color}'></span>{name} {score} 分</div>"
        f"<div class='sub'>{light.index[-1]:%Y 年 %m 月}・每月公布</div>"
        f"<div class='dots'>{dots}</div><div class='sub'>近 12 個月（滑鼠移上去看分數）</div></section>"
    )
else:
    tiles.append("<section class='tile'><div class='t'>景氣對策信號（國發會）</div><div class='v'>—</div>"
                 "<div class='miss'>請在 data/business_light.csv 填入每月分數</div></section>")

bar = "".join(f"<span class='seg{' on' if i < sig['score'] else ''}'></span>" for i in range(6))
adj_sum = sum(p for *_, p, _ in sig["adj"])
veto = (f"<div class='veto'>⚠️ 一票否決：指數跌破年線且年線下彎，持股上限壓到 "
        f"{live['盤勢分數']['一票否決上限']}%</div>") if sig["veto"] else ""

css = f"""
<style>
.mk{{font-size:{font}px;line-height:1.45}}
.mk .head{{display:flex;flex-wrap:wrap;align-items:center;gap:10px 28px;padding:10px 14px;margin-bottom:10px;
  border:1px solid rgba(128,128,128,.25);border-radius:8px}}
.mk .muted,.mk .t,.mk .sub,.mk .note,.mk .unit,.mk .stale{{opacity:.68}}
.mk .score b{{font-size:1.9em;line-height:1;margin:0 4px}}
.mk .bar{{display:inline-flex;gap:3px;vertical-align:middle;margin-left:8px}}
.mk .seg{{width:18px;height:10px;border-radius:2px;background:rgba(128,128,128,.25)}}.mk .seg.on{{background:{LINE}}}
.mk .cap{{font-size:1.25em;font-weight:700}}.mk .cap small{{font-weight:400;font-size:.7em;opacity:.68}}
.mk .veto{{color:{UP};font-weight:600;width:100%}}
.mk .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax({cfg['顯示']['欄寬']}px,1fr));gap:10px}}
.mk .tile{{border:1px solid rgba(128,128,128,.25);border-radius:8px;padding:9px 12px}}
.mk .t{{font-size:.85em}}.mk .v{{font-size:1.35em;font-weight:700;margin:1px 0}}.mk .unit{{font-size:.6em;font-weight:400}}
.mk .delta{{font-size:.62em;font-weight:500;margin-left:8px}}.mk .sub{{font-size:.8em}}
.mk .spark{{width:100%;height:34px;margin:4px 0}}.mk .zero{{stroke:rgba(128,128,128,.35)}}
.mk .rule{{display:grid;grid-template-columns:auto 1fr;gap:0 6px;font-size:.8em;margin-top:3px}}.mk .rule .note{{grid-column:2}}
.mk .chip{{display:inline-block;min-width:24px;text-align:center;border-radius:4px;font-weight:700;font-size:.9em}}
.mk .chip.pos{{background:rgba(214,69,69,.15);color:{UP}}}.mk .chip.neg{{background:rgba(31,138,76,.15);color:{DOWN}}}
.mk .chip.neu{{background:rgba(128,128,128,.15)}}
.mk .lamp{{display:inline-block;width:.8em;height:.8em;border-radius:50%;margin-right:6px}}
.mk .dots{{display:flex;gap:4px;margin:8px 0 2px}}.mk .dot{{width:14px;height:14px;border-radius:50%}}
.mk .miss{{color:{UP};font-size:.8em}}
</style>"""

st.html(
    css
    + f"<div class='mk'><div class='head'><span class='muted'>資料日期 {asof:%Y/%m/%d}</span>"
    + f"<span class='score'>盤勢分數<b>{sig['score']}</b><span class='muted'>/ 6</span><span class='bar'>{bar}</span></span>"
    + f"<span class='cap'>持股上限 {sig['cap']}% <small>（基本 {sig['base']} 分，擴充指標 {adj_sum:+d}）</small></span>"
    + f"{veto}</div><div class='grid'>{''.join(tiles)}</div></div>"
)

with st.expander("查看歷史資料"):
    st.dataframe(hist.sort_index(ascending=False).round(2), use_container_width=True)
    st.download_button("下載 CSV", hist.to_csv(encoding="utf-8-sig"), "market.csv", "text/csv",
                       disabled=demo)

st.caption(
    "資料來源：Yahoo Finance（加權指數、費半、VIX）、FinMind（匯率、外資買賣超、融資餘額、期貨法人與小台未平倉、景氣燈號）、"
    "臺灣期貨交易所（選擇權賣買權比）。貪婪恐慌指數為本站以 VIX、融資變化、指數乖離、P/C 比自行計算。"
)
