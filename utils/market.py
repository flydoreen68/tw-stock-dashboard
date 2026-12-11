"""每日盤勢：大盤、資金、期貨籌碼、情緒與景氣指標的抓取、存檔與盤勢分數計算

和 twse.py 一樣不依賴 Streamlit，網站和每日自動更新程式（GitHub Actions）共用。
所有門檻都寫在專案根目錄的 market_config.yaml，不寫死在程式裡。
"""
import copy
import io
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
HISTORY_FILE = DATA_DIR / "market.csv"          # 每日指標
LIGHT_FILE = DATA_DIR / "business_light.csv"    # 景氣對策信號（每月）
CONFIG_FILE = ROOT / "market_config.yaml"
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
PC_RATIO_URL = "https://www.taifex.com.tw/cht/3/pcRatioDown"

# 欄位名稱 → 頁面顯示用的說明
COLUMNS = {
    "加權指數": "加權指數收盤",
    "費半": "費城半導體指數收盤（美股前一晚）",
    "美國VIX": "美國 VIX 恐慌指數（美股前一晚）",
    "美元台幣": "美元兌台幣即期匯率（買賣中價）",
    "外資買賣超_億": "外資（含外資自營商）上市現貨買賣超，億元",
    "融資餘額_億": "上市融資餘額，億元",
    "外資台指期淨未平倉_口": "外資台指期多單減空單未平倉，口",
    "散戶小台多空比_百分比": "散戶小台淨多單占全市場未平倉，%",
    "PC未平倉比_百分比": "台指選擇權賣權／買權未平倉量比，%",
}

DEFAULT_CONFIG = {
    "顯示": {"字體大小": 15, "走勢天數": 60, "欄寬": 230},
    "資料": {"首次回補天數": 420},
    "盤勢分數": {
        "大盤年線天數": 240, "費半年線天數": 240, "外資5日賣超警戒_億": 1000,
        "台幣20日貶值警戒_百分比": 2.0, "融資20日增幅過熱_百分比": 5.0,
        "頭部判斷_指數20日漲幅上限_百分比": 2.0, "融資單日大減_億": 300, "長紅K漲幅_百分比": 1.5,
        "持股上限": [{"分數至少": 5, "上限": 100}, {"分數至少": 3, "上限": 60},
                 {"分數至少": 1, "上限": 30}, {"分數至少": 0, "上限": 10}],
        "一票否決上限": 30,
    },
    "擴充指標": {
        "資金流向_天數": 3, "資金流向_匯率變動_百分比": 0.5, "外資期貨空單_5日增加_口": 10000,
        "散戶多空比_偏多警戒_百分比": 20, "散戶多空比_偏空警戒_百分比": -20,
        "VIX_高檔百分位": 90, "貪婪門檻": 80, "恐懼門檻": 20,
    },
}

# 景氣對策信號分數 → 燈號（國發會標準）
LIGHTS = [(38, "紅燈", "#d64545"), (32, "黃紅燈", "#e08a2c"), (23, "綠燈", "#2e9e5b"),
          (17, "黃藍燈", "#4f8fc0"), (0, "藍燈", "#2f5fa8")]


def light_of(score):
    return next((name, color) for th, name, color in LIGHTS if score >= th)


# ===== 設定檔 =====
def load_config(path=CONFIG_FILE):
    """讀 market_config.yaml；沒有檔案或沒裝 pyyaml 時用預設值"""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    path = Path(path)
    if path.exists():
        try:
            import yaml
            user = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            for key, value in user.items():
                if isinstance(value, dict) and key in cfg:
                    cfg[key].update(value)
                else:
                    cfg[key] = value
        except ImportError:
            pass
    return cfg


# ===== 抓資料 =====
class Fetcher:
    """每個指標一個方法；單一指標失敗不影響其他指標"""

    def __init__(self, token="", wait=0.5):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "Mozilla/5.0"
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"
        self.wait = wait
        self.errors = []

    def finmind(self, dataset, start, end, data_id=None):
        params = {"dataset": dataset, "start_date": start, "end_date": end}
        if data_id:
            params["data_id"] = data_id
        resp = self.session.get(FINMIND_URL, params=params, timeout=30)
        data = resp.json()
        time.sleep(self.wait)
        if data.get("status") != 200:
            raise RuntimeError(f"FinMind {dataset}：{data.get('msg')}")
        return pd.DataFrame(data.get("data", []))

    def safe(self, name, fn, *args):
        """執行一個抓取函式：成功回傳資料，失敗記錄錯誤並回傳 None"""
        try:
            s = fn(*args)
            if s is None or len(s) == 0:
                raise RuntimeError("沒有資料")
            print(f"  ✅ {name}：{len(s)} 筆")
            return s
        except Exception as e:
            print(f"  ❌ {name}：{type(e).__name__}: {e}")
            self.errors.append(f"{name}：{e}")
            return None

    def yahoo_close(self, ticker, start, end):
        import yfinance as yf
        df = yf.download(ticker, start=start, end=end, auto_adjust=False, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        s = df["Close"].dropna()
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
        return s

    def usd_twd(self, start, end):
        df = self.finmind("TaiwanExchangeRate", start, end, "USD")
        for c in ("spot_buy", "spot_sell"):
            df[c] = pd.to_numeric(df[c], errors="coerce").where(lambda x: x > 0)
        df["mid"] = df[["spot_buy", "spot_sell"]].mean(axis=1)
        return df.set_index(pd.to_datetime(df["date"]))["mid"].dropna()

    def foreign_net(self, start, end):
        df = self.finmind("TaiwanStockTotalInstitutionalInvestors", start, end)
        df = df[df["name"].isin(["Foreign_Investor", "Foreign_Dealer_Self"])].copy()
        df["net"] = pd.to_numeric(df["buy"]) - pd.to_numeric(df["sell"])
        return df.groupby(pd.to_datetime(df["date"]))["net"].sum() / 1e8

    def margin_balance(self, start, end):
        df = self.finmind("TaiwanStockTotalMarginPurchaseShortSale", start, end)
        df = df[df["name"] == "MarginPurchaseMoney"]
        s = pd.to_numeric(df["TodayBalance"]).set_axis(pd.to_datetime(df["date"]))
        if s.median() < 1e10:  # 單位是仟元時換算成元
            s = s * 1000
        return s / 1e8

    def _inst_net_oi(self, futures_id, start, end, who=None):
        df = self.finmind("TaiwanFuturesInstitutionalInvestors", start, end, futures_id)
        if who:
            df = df[df["institutional_investors"].astype(str).str.contains(who)].copy()
        df["net"] = (pd.to_numeric(df["long_open_interest_balance_volume"])
                     - pd.to_numeric(df["short_open_interest_balance_volume"]))
        return df.groupby(pd.to_datetime(df["date"]))["net"].sum()

    def foreign_tx_oi(self, start, end):
        return self._inst_net_oi("TX", start, end, who="外資")

    def retail_mtx_ratio(self, start, end):
        """散戶淨多單 ＝ −（三大法人小台淨未平倉），再除以小台全市場未平倉"""
        inst = self._inst_net_oi("MTX", start, end)
        df = self.finmind("TaiwanFuturesDaily", start, end, "MTX")
        if "trading_session" in df.columns:
            df = df[df["trading_session"] == "position"]  # 只取一般交易時段
        oi = pd.to_numeric(df["open_interest"], errors="coerce").groupby(pd.to_datetime(df["date"])).sum()
        both = pd.concat([inst, oi], axis=1, keys=["inst", "oi"]).dropna()
        both = both[both["oi"] > 0]
        return -both["inst"] / both["oi"] * 100

    def pc_ratio(self, start, end):
        """選擇權賣權／買權未平倉比（%）：先試期交所，失敗改用 FinMind 台指選擇權每日資料自己算"""
        try:
            return self._pc_ratio_taifex(start, end)
        except Exception as e:
            print(f"    期交所查詢失敗（{type(e).__name__}: {e}），改用 FinMind 計算")
            return self._pc_ratio_finmind(start, end)

    def _pc_ratio_taifex(self, start, end):
        """期交所一次最多查一個月，分段查詢"""
        parts = []
        d0 = datetime.strptime(start, "%Y-%m-%d")
        d1 = datetime.strptime(end, "%Y-%m-%d")
        while d0 <= d1:
            e = min(d0 + timedelta(days=30), d1)
            resp = self.session.post(PC_RATIO_URL, timeout=30, data={
                "queryStartDate": d0.strftime("%Y/%m/%d"), "queryEndDate": e.strftime("%Y/%m/%d")})
            text = resp.content.decode("cp950", errors="ignore")
            if resp.status_code != 200 or "未平倉" not in text[:300]:
                raise RuntimeError(f"HTTP {resp.status_code}，回傳內容開頭：{text[:80]!r}")
            df = pd.read_csv(io.StringIO(text))
            df.columns = [c.strip() for c in df.columns]
            col = [c for c in df.columns if "未平倉" in c and "比" in c][0]
            parts.append(pd.Series(pd.to_numeric(df[col], errors="coerce").values,
                                   index=pd.to_datetime(df[df.columns[0]].astype(str).str.strip())))
            d0 = e + timedelta(days=1)
            time.sleep(1.5)
        return pd.concat(parts).sort_index()

    def _pc_ratio_finmind(self, start, end):
        """台指選擇權（TXO）所有履約價的賣權未平倉 ÷ 買權未平倉 × 100，每月分段查詢"""
        parts = []
        d0 = datetime.strptime(start, "%Y-%m-%d")
        d1 = datetime.strptime(end, "%Y-%m-%d")
        while d0 <= d1:
            e = min(d0 + timedelta(days=30), d1)
            df = self.finmind("TaiwanOptionDaily", d0.strftime("%Y-%m-%d"), e.strftime("%Y-%m-%d"), "TXO")
            if not df.empty:
                if "trading_session" in df.columns:
                    df = df[df["trading_session"] == "position"]
                side = df["call_put"].astype(str).str.lower().map(
                    lambda v: "put" if ("put" in v or "賣" in v) else "call")
                oi = pd.to_numeric(df["open_interest"], errors="coerce")
                t = oi.groupby([pd.to_datetime(df["date"]), side]).sum().unstack()
                parts.append(t["put"] / t["call"] * 100)
            d0 = e + timedelta(days=1)
        return pd.concat(parts).sort_index().dropna()

    def business_light(self, start, end):
        df = self.finmind("TaiwanBusinessIndicator", start, end)
        col = [c for c in df.columns if "monitoring" in c and "color" not in c][0]
        return pd.to_numeric(df[col], errors="coerce").set_axis(pd.to_datetime(df["date"])).dropna()


def _taipei_today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def update_history(cfg, token=""):
    """抓新資料、和舊資料合併後存檔；回傳 (每日資料, 錯誤清單)"""
    old = read_history()
    today = _taipei_today()
    full_start = (today - timedelta(days=int(cfg["資料"]["首次回補天數"]))).strftime("%Y-%m-%d")
    recent_start = (old.index.max() - timedelta(days=15)).strftime("%Y-%m-%d") if old is not None else full_start
    end = today.strftime("%Y-%m-%d")
    yahoo_end = (today + timedelta(days=1)).strftime("%Y-%m-%d")

    def start_for(col):
        """已經有足夠歷史的指標只補最近 15 天（補上晚公布的資料）；新指標或資料太少的，從頭回補"""
        if old is not None and col in old and old[col].notna().sum() >= 200:
            return recent_start
        return full_start

    print(f"抓取到 {end}（已有資料的指標從 {recent_start} 開始補，新指標從 {full_start} 回補）")
    f = Fetcher(token)
    jobs = [
        ("加權指數", "加權指數", f.yahoo_close, "^TWII"),
        ("費半", "費城半導體", f.yahoo_close, "^SOX"),
        ("美國VIX", "美國 VIX", f.yahoo_close, "^VIX"),
        ("美元台幣", "美元／台幣", f.usd_twd, None),
        ("外資買賣超_億", "外資現貨買賣超", f.foreign_net, None),
        ("融資餘額_億", "融資餘額", f.margin_balance, None),
        ("外資台指期淨未平倉_口", "外資台指期未平倉", f.foreign_tx_oi, None),
        ("散戶小台多空比_百分比", "散戶小台多空比", f.retail_mtx_ratio, None),
        ("PC未平倉比_百分比", "選擇權 P/C 比", f.pc_ratio, None),
    ]
    cols = {}
    for col, name, fn, ticker in jobs:
        start = start_for(col)
        args = (ticker, start, yahoo_end) if ticker else (start, end)
        cols[col] = f.safe(name, fn, *args)
    got = {k: v for k, v in cols.items() if v is not None}
    if got:
        new = pd.concat(got, axis=1)
        new.index = pd.to_datetime(new.index).normalize()
        for col in ("費半", "美國VIX", "美元台幣"):  # 台股開盤、美股休市的日子沿用前一筆
            if col in new:
                new[col] = new[col].ffill()
        trade_days = new["加權指數"].dropna().index if "加權指數" in new else new.index
        if old is not None and "加權指數" in old:
            trade_days = trade_days.union(old["加權指數"].dropna().index)
        new = new[new.index.isin(trade_days)]  # 只保留台股交易日
        hist = new.combine_first(old) if old is not None else new
        hist = hist[~hist.index.duplicated(keep="last")].sort_index()
        DATA_DIR.mkdir(exist_ok=True)
        hist.index.name = "date"
        hist.to_csv(HISTORY_FILE, encoding="utf-8-sig")
    else:
        hist = old

    light = f.safe("景氣燈號", f.business_light,
                   (today - timedelta(days=800)).strftime("%Y-%m-%d"), end)
    if light is not None:
        save_light(light)
    else:
        print("  景氣燈號沿用 data/business_light.csv（可在 GitHub 網頁上直接編輯，每月加一行）")
    return hist, f.errors


def read_history():
    if not HISTORY_FILE.exists():
        return None
    df = pd.read_csv(HISTORY_FILE, encoding="utf-8-sig", index_col="date", parse_dates=["date"])
    return df if not df.empty else None


def save_light(light):
    out = pd.DataFrame({"月份": light.index.strftime("%Y-%m"), "分數": light.astype(int).values})
    old = read_light()
    if old is not None:
        prev = pd.DataFrame({"月份": old.index.strftime("%Y-%m"), "分數": old.astype(int).values})
        out = pd.concat([prev, out]).drop_duplicates("月份", keep="last")
    DATA_DIR.mkdir(exist_ok=True)
    out.sort_values("月份").to_csv(LIGHT_FILE, index=False, encoding="utf-8-sig")


def read_light():
    """景氣對策信號（月份, 分數）；自動抓不到時，可以手動在 data/business_light.csv 加一行"""
    if not LIGHT_FILE.exists():
        return None
    df = pd.read_csv(LIGHT_FILE, encoding="utf-8-sig", comment="#", dtype={"月份": str})
    if df.empty:
        return None
    s = pd.Series(pd.to_numeric(df["分數"]).values, index=pd.to_datetime(df["月份"] + "-01"))
    return s.sort_index()


# ===== 計算 =====
def pct_rank(s, window=250):
    """最新值在過去一年裡的百分位（0～100）"""
    return s.rolling(window, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean() * 100, raw=True)


def fear_greed(h):
    """自建貪婪恐慌指數（0 恐懼～100 貪婪）：各成分取一年百分位後平均"""
    parts = []
    if "美國VIX" in h:
        parts.append(100 - pct_rank(h["美國VIX"].ffill()))
    if "融資餘額_億" in h:
        parts.append(pct_rank(h["融資餘額_億"].ffill().pct_change(20)))
    if "加權指數" in h:
        tw = h["加權指數"].ffill()
        parts.append(pct_rank(tw / tw.rolling(125, min_periods=60).mean()))
    if "PC未平倉比_百分比" in h:
        parts.append(100 - pct_rank(h["PC未平倉比_百分比"].ffill()))
    if not parts:
        return None
    return pd.concat(parts, axis=1).mean(axis=1, skipna=True)


def compute_signals(h, cfg):
    """盤勢分數：基本 5 項（最高 6 分）＋擴充指標加減分，再換算成持股上限

    items / adj 的每一筆是 (對應欄位, 規則名稱, 分數, 說明)
    """
    c, x = cfg["盤勢分數"], cfg["擴充指標"]

    def col(name):
        return h[name].dropna() if name in h else pd.Series(dtype=float)

    items, adj, veto = [], [], False
    tw, sox = col("加權指數"), col("費半")
    fx, fn, mg = col("美元台幣"), col("外資買賣超_億"), col("融資餘額_億")

    n = int(c["大盤年線天數"])
    if len(tw) > n + 20:
        ma = tw.rolling(n).mean()
        above = tw.iloc[-1] > ma.iloc[-1]
        veto = (not above) and ma.iloc[-1] < ma.iloc[-21]
        items.append(("加權指數", "大盤在年線之上", 2 if above else 0,
                      f"距年線 {tw.iloc[-1] / ma.iloc[-1] * 100 - 100:+.1f}%"))
    n = int(c["費半年線天數"])
    if len(sox) > n:
        ma = sox.rolling(n).mean()
        items.append(("費半", "費半在年線之上", 1 if sox.iloc[-1] > ma.iloc[-1] else 0,
                      f"距年線 {sox.iloc[-1] / ma.iloc[-1] * 100 - 100:+.1f}%"))
    if len(fx) > 21 and len(fn) > 5:
        f5 = fn.iloc[-5:].sum()
        dep = (fx.iloc[-1] / fx.iloc[-21] - 1) * 100  # 美元台幣上升＝台幣貶值
        ok = f5 > -c["外資5日賣超警戒_億"] and dep < c["台幣20日貶值警戒_百分比"]
        items.append(("外資買賣超_億", "外資與匯率未見大幅撤出", 1 if ok else 0,
                      f"外資5日 {f5:+,.0f} 億、台幣20日 {-dep:+.1f}%"))
    if len(mg) > 21 and len(tw) > 21:
        mg20 = (mg.iloc[-1] / mg.iloc[-21] - 1) * 100
        tw20 = (tw.iloc[-1] / tw.iloc[-21] - 1) * 100
        top = mg20 > c["融資20日增幅過熱_百分比"] and tw20 < c["頭部判斷_指數20日漲幅上限_百分比"]
        items.append(("融資餘額_億", "融資未見頭部型態", 0 if top else 1,
                      f"融資20日 {mg20:+.1f}%、指數20日 {tw20:+.1f}%"))
        drop = mg.diff().iloc[-10:].min()
        red = tw.pct_change().iloc[-1] * 100 >= c["長紅K漲幅_百分比"]
        items.append(("融資餘額_億", "融資大減後長紅（落底訊號）",
                      1 if (drop <= -c["融資單日大減_億"] and red) else 0,
                      f"10 日內最大單日減 {drop:,.0f} 億"))

    days = int(x["資金流向_天數"])
    if len(fx) > days and len(fn) > days:
        fsum = fn.iloc[-days:].sum()
        chg = (fx.iloc[-1] / fx.iloc[-1 - days] - 1) * 100
        th = x["資金流向_匯率變動_百分比"]
        p = -1 if (fsum < 0 and chg > th) else (1 if (fsum > 0 and chg < -th) else 0)
        adj.append(("美元台幣", "資金流向（外資＋匯率）", p, f"外資{days}日 {fsum:+,.0f} 億、台幣 {-chg:+.2f}%"))
    oi = col("外資台指期淨未平倉_口")
    if len(oi) > 5 and len(fn) > 5:
        d5 = oi.iloc[-1] - oi.iloc[-6]
        p = -1 if (d5 < -x["外資期貨空單_5日增加_口"] and fn.iloc[-5:].sum() < 0) else 0
        adj.append(("外資台指期淨未平倉_口", "外資期貨空單＋現貨賣超", p, f"5 日變化 {d5:+,.0f} 口"))
    rr = col("散戶小台多空比_百分比")
    if len(rr):
        v = rr.iloc[-1]
        p = -1 if v > x["散戶多空比_偏多警戒_百分比"] else (1 if v < x["散戶多空比_偏空警戒_百分比"] else 0)
        adj.append(("散戶小台多空比_百分比", "散戶多空比（反向指標）", p, f"{v:+.1f}%"))
    vix = col("美國VIX")
    if len(vix) > 80:
        pr = pct_rank(vix)
        high = pr.iloc[-10:].max() >= x["VIX_高檔百分位"]
        falling = vix.iloc[-1] < vix.iloc[-6:].max() * 0.9
        adj.append(("美國VIX", "恐慌高點已過", 1 if (high and falling) else 0, f"一年百分位 {pr.iloc[-1]:.0f}"))
    fg = fear_greed(h)
    if fg is not None and not fg.dropna().empty:
        v = fg.dropna().iloc[-1]
        p = -1 if v >= x["貪婪門檻"] else (1 if v <= x["恐懼門檻"] else 0)
        adj.append(("貪婪恐慌", "貪婪恐慌（反向指標）", p, f"{v:.0f} 分"))

    base = sum(p for *_, p, _ in items)
    score = max(0, min(6, base + sum(p for *_, p, _ in adj)))
    rules = sorted(c["持股上限"], key=lambda r: -r["分數至少"])
    cap = next((r["上限"] for r in rules if score >= r["分數至少"]), rules[-1]["上限"])
    if veto:
        cap = min(cap, c["一票否決上限"])
    return {"items": items, "adj": adj, "base": base, "score": score, "cap": cap,
            "veto": veto, "fear_greed": fg}


def demo_history(days=300, seed=7):
    """模擬資料：只用來在沒有真實資料時預覽版面"""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=days)
    walk = lambda s, v: s * np.exp(np.cumsum(rng.normal(0, v, days)))  # noqa: E731
    h = pd.DataFrame(index=idx)
    h["加權指數"] = walk(22000, 0.011) * np.linspace(1, 1.25, days)
    h["費半"] = walk(6000, 0.018)
    h["美國VIX"] = np.clip(18 + np.cumsum(rng.normal(0, 0.8, days)) * 0.3, 11, 45)
    h["美元台幣"] = 31 + np.cumsum(rng.normal(0, 0.05, days))
    h["外資買賣超_億"] = rng.normal(-20, 180, days)
    h["融資餘額_億"] = 3200 + np.cumsum(rng.normal(3, 25, days))
    h["外資台指期淨未平倉_口"] = -30000 + np.cumsum(rng.normal(0, 2500, days))
    h["散戶小台多空比_百分比"] = np.clip(np.cumsum(rng.normal(0, 3, days)) * 0.5, -45, 45)
    h["PC未平倉比_百分比"] = 110 + np.cumsum(rng.normal(0, 3, days)) * 0.4
    light = pd.Series([33, 35, 36, 38, 37, 34, 31, 29, 30, 32, 35, 36],
                      index=pd.date_range(end=pd.Timestamp.today().replace(day=1), periods=12, freq="MS"))
    return h, light


def token_from_env():
    return os.environ.get("FINMIND_TOKEN", "")
