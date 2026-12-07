"""圖表：所有 Plotly 圖表都在這裡產生，頁面只負責排版"""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

UP_COLOR = "red"      # 台股習慣：漲紅
DOWN_COLOR = "green"  # 台股習慣：跌綠
INST_COLORS = {"外資": "#4C9BE8", "投信": "#F2A93B", "自營商": "#9B7FD1"}


def kline_chart(df):
    """K 線圖 + 均線 + 成交量"""
    dates = df.index.strftime("%Y-%m-%d")  # 日期轉成文字，才能跳過假日空白

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.7, 0.3], vertical_spacing=0.03,
    )
    fig.add_trace(
        go.Candlestick(
            x=dates,
            open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
            name="K線",
            increasing_line_color=UP_COLOR, increasing_fillcolor=UP_COLOR,
            decreasing_line_color=DOWN_COLOR, decreasing_fillcolor=DOWN_COLOR,
        ),
        row=1, col=1,
    )
    for ma, color in [("MA5", "orange"), ("MA20", "deepskyblue"), ("MA60", "violet")]:
        fig.add_trace(
            go.Scatter(x=dates, y=df[ma], name=ma, line=dict(color=color, width=1.3)),
            row=1, col=1,
        )
    vol_colors = [UP_COLOR if c >= o else DOWN_COLOR for o, c in zip(df["Open"], df["Close"])]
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
    return fig


def institutional_chart(inst):
    """三大法人每日買賣超（正數往上、負數往下）"""
    fig = go.Figure()
    for col, color in INST_COLORS.items():
        fig.add_trace(go.Bar(x=inst.index, y=inst[col], name=col, marker_color=color))
    fig.update_layout(
        barmode="relative",
        height=350,
        hovermode="x unified",
        legend=dict(orientation="h", y=1.1, x=0),
        margin=dict(l=10, r=10, t=40, b=10),
    )
    fig.update_xaxes(type="category", nticks=10)
    return fig


def revenue_chart(rev):
    """月營收（長條，左軸）+ 年增率（折線，右軸）"""
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(x=rev["label"], y=rev["revenue_e8"], name="月營收（億）", marker_color="#4C9BE8"),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(x=rev["label"], y=rev["yoy"], name="年增率（%）",
                   mode="lines+markers", line=dict(color="#F2A93B")),
        secondary_y=True,
    )
    fig.update_layout(
        height=380, hovermode="x unified",
        legend=dict(orientation="h", y=1.12, x=0),
        margin=dict(l=10, r=10, t=40, b=10),
    )
    fig.update_xaxes(type="category")
    fig.update_yaxes(title_text="億元", secondary_y=False)
    fig.update_yaxes(title_text="%", secondary_y=True, showgrid=False)
    return fig


def eps_chart(q):
    """每季 EPS"""
    eps = q["EPS"].astype(float)
    fig = go.Figure(
        go.Bar(
            x=q.index, y=eps,
            marker_color=[UP_COLOR if v >= 0 else DOWN_COLOR for v in eps.fillna(0)],
            text=eps.round(2), textposition="outside",
        )
    )
    fig.update_layout(height=350, margin=dict(l=10, r=10, t=20, b=10))
    fig.update_xaxes(type="category")
    return fig


def margin_chart(q):
    """每季毛利率"""
    fig = go.Figure(
        go.Scatter(
            x=q.index, y=q["毛利率"], mode="lines+markers+text",
            text=q["毛利率"].round(1), textposition="top center",
            line=dict(color="#F2A93B"),
        )
    )
    fig.update_layout(height=350, margin=dict(l=10, r=10, t=20, b=10))
    fig.update_xaxes(type="category")
    return fig


# ===== 類股資金動向 =====
FLOW_SCALE = [[0, "#1a9850"], [0.5, "#eeeeee"], [1, "#d73027"]]  # 綠（流出）→ 灰 → 紅（流入）


def sector_treemap(flow):
    """類股熱力圖：方塊大小＝成交金額，顏色＝資金流入／流出"""
    limit = max(abs(flow["占比變化"].min()), abs(flow["占比變化"].max()))
    fig = px.treemap(
        flow,
        path=[px.Constant("上市類股"), "族群", "類股"],
        values="成交金額(億)",
        color="占比變化",
        color_continuous_scale=FLOW_SCALE,
        range_color=[-limit, limit],  # 讓 0 剛好在中間的灰色
        hover_data={"占比": ":.2f", "占比變化": ":+.2f", "成交金額(億)": ":,.0f"},
    )
    fig.update_traces(textinfo="label+value", texttemplate="%{label}<br>%{value:,.0f} 億")
    fig.update_layout(
        height=520,
        margin=dict(l=10, r=10, t=30, b=10),
        coloraxis_colorbar=dict(title="占比變化<br>（百分點）"),
    )
    return fig


def sector_flow_bar(flow):
    """各類股資金流入／流出排行"""
    data = flow.sort_values("占比變化")
    fig = go.Figure(
        go.Bar(
            x=data["占比變化"], y=data["類股"], orientation="h",
            marker_color=[UP_COLOR if v >= 0 else DOWN_COLOR for v in data["占比變化"]],
            text=data["占比變化"].map(lambda v: f"{v:+.2f}"), textposition="outside",
        )
    )
    fig.update_layout(
        height=max(400, 22 * len(data)),
        margin=dict(l=10, r=40, t=20, b=10),
        xaxis_title="占比變化（百分點）",
    )
    return fig


def sector_share_trend(share_trend, sectors):
    """選定類股的成交金額占比走勢"""
    fig = go.Figure()
    dates = share_trend.index.strftime("%m-%d")
    for s in sectors:
        fig.add_trace(go.Scatter(x=dates, y=share_trend[s], name=s, mode="lines+markers"))
    fig.update_layout(
        height=380, hovermode="x unified",
        legend=dict(orientation="h", y=1.12, x=0),
        margin=dict(l=10, r=10, t=40, b=10),
        yaxis_title="成交金額占比（%）",
    )
    fig.update_xaxes(type="category")
    return fig


def stock_treemap(stocks, max_items=40):
    """類股內個股熱力圖：方塊大小＝成交金額，顏色＝和前幾日平均相比的量能變化"""
    data = stocks.sort_values("成交金額", ascending=False).head(max_items).copy()
    data["標籤"] = data["代號"] + " " + data["名稱"]
    data["顏色"] = data["量能變化(%)"].clip(-100, 100)  # 爆量的股票不要讓顏色比例失真
    fig = px.treemap(
        data,
        path=["標籤"],
        values="成交金額(億)",
        color="顏色",
        color_continuous_scale=FLOW_SCALE,
        range_color=[-100, 100],
        custom_data=["量能變化(%)", "資金增減(億)", "漲跌幅(%)"],
    )
    fig.update_traces(
        texttemplate="%{label}<br>%{value:,.1f} 億",
        hovertemplate=(
            "<b>%{label}</b><br>成交金額：%{value:,.1f} 億"
            "<br>量能變化：%{customdata[0]:+.0f}%"
            "<br>資金增減：%{customdata[1]:+,.1f} 億"
            "<br>漲跌幅：%{customdata[2]:+.2f}%<extra></extra>"
        ),
    )
    fig.update_layout(
        height=480,
        margin=dict(l=10, r=10, t=10, b=10),
        coloraxis_colorbar=dict(title="量能變化<br>（%）"),
    )
    return fig


def stock_flow_bar(stocks, top_n=10):
    """類股內資金增加、減少最多的個股"""
    ranked = stocks.sort_values("資金增減(億)")
    data = pd.concat([ranked.head(top_n), ranked.tail(top_n)]).drop_duplicates("代號")
    labels = data["代號"] + " " + data["名稱"]
    fig = go.Figure(
        go.Bar(
            x=data["資金增減(億)"], y=labels, orientation="h",
            marker_color=[UP_COLOR if v >= 0 else DOWN_COLOR for v in data["資金增減(億)"]],
            text=data["資金增減(億)"].map(lambda v: f"{v:+,.1f}"), textposition="outside",
        )
    )
    fig.update_layout(
        height=max(380, 24 * len(data)),
        margin=dict(l=10, r=40, t=20, b=10),
        xaxis_title="成交金額增減（億，和前幾日平均相比）",
    )
    return fig


def sector_institutional_chart(summary):
    """三大法人類股買賣超（估算，億元）"""
    data = summary.sort_values("合計")
    fig = go.Figure()
    for col, color in INST_COLORS.items():
        fig.add_trace(
            go.Bar(x=data[col], y=data["類股"], name=col, orientation="h", marker_color=color)
        )
    fig.add_trace(
        go.Scatter(
            x=data["合計"], y=data["類股"], name="合計", mode="markers",
            marker=dict(symbol="diamond", size=9, color="#333333", line=dict(color="white", width=1)),
        )
    )
    fig.update_layout(
        barmode="relative",
        height=max(450, 22 * len(data)),
        hovermode="y unified",
        legend=dict(orientation="h", y=1.04, x=0),
        margin=dict(l=10, r=10, t=40, b=10),
        xaxis_title="買賣超金額（億元，估算）",
    )
    return fig
