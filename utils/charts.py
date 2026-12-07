"""圖表：所有 Plotly 圖表都在這裡產生，頁面只負責排版"""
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
