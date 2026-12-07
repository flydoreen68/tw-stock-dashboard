"""臺灣證券交易所資料：抓取、解析、存檔與讀檔

這個模組只用到 pandas 和 requests，不依賴 Streamlit，
所以網站（Streamlit）和每日自動更新程式（GitHub Actions）都可以共用。
"""
import time
from pathlib import Path

import pandas as pd
import requests

SECTOR_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/BFIAMU"    # 各類指數日成交量值
STOCKS_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"  # 每日收盤行情
INST_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"                 # 三大法人買賣超日報

# 證交所的「電子」和「化學生技醫療」是其他類股加總而成，要排除以免重複計算
SECTOR_AGGREGATES = ["電子", "化學生技醫療"]
ELECTRONICS = [
    "半導體", "電腦及週邊設備", "光電", "通信網路",
    "電子零組件", "電子通路", "資訊服務", "其他電子",
]

# 證交所的欄位名稱 → 合併成三大法人（外資包含外資自營商）
INST_COLUMNS = {
    "外資": ["外陸資買賣超股數(不含外資自營商)", "外資自營商買賣超股數"],
    "投信": ["投信買賣超股數"],
    "自營商": ["自營商買賣超股數"],
}

# 每日自動更新的資料存在專案的 data 資料夾
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_FILES = {
    "sector": DATA_DIR / "sector.csv",
    "stocks": DATA_DIR / "stocks.csv",
    "inst": DATA_DIR / "inst.csv",
}


def _get_json(url, params, wait):
    """向證交所發出請求；wait 秒數是為了不要查詢太快被暫時封鎖"""
    time.sleep(wait)
    resp = requests.get(
        url,
        params={**params, "response": "json"},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    return resp.json()  # 如果被證交所擋下，回傳的不是 JSON，這裡會出錯


def _to_number(series):
    return pd.to_numeric(series.astype(str).str.replace(",", ""), errors="coerce")


# ===== 1. 類股成交量值 =====
def fetch_sector_day(date_str, wait=1):
    """某一天（YYYYMMDD）上市各類股的成交金額；非交易日或尚未公布回傳 None"""
    data = _get_json(SECTOR_URL, {"date": date_str}, wait)
    if data.get("stat") != "OK" or not data.get("data"):
        return None

    df = pd.DataFrame(data["data"], columns=data["fields"])
    df["類股"] = df["分類指數名稱"].str.strip().str.replace("類指數", "", regex=False)
    df["成交金額"] = _to_number(df["成交金額"])
    df["漲跌點數"] = _to_number(df["漲跌指數"])
    df = df[~df["類股"].isin(SECTOR_AGGREGATES)]
    df["date"] = pd.to_datetime(date_str)
    return df[["date", "類股", "成交金額", "漲跌點數"]]


# ===== 2. 個股收盤行情 =====
def _find_quote_table(data):
    """在證交所回傳的多張表格中，找出「每日收盤行情」那一張（有證券代號和成交金額欄位）"""
    for table in data.get("tables", []):
        fields = table.get("fields", [])
        if "證券代號" in fields and "成交金額" in fields:
            return fields, table.get("data", [])
    return None, None


def _parse_sign(text):
    """「漲跌(+/-)」欄位是 HTML，例如 <p style= color:red>+</p>，取出正負號"""
    text = str(text)
    if ">-<" in text or text.strip() == "-":
        return -1
    if ">+<" in text or text.strip() == "+":
        return 1
    return 0


def fetch_stocks_day(date_str, wait=1):
    """某一天所有上市股票的成交金額、收盤價、漲跌；非交易日或尚未公布回傳 None"""
    data = _get_json(STOCKS_URL, {"date": date_str, "type": "ALLBUT0999"}, wait)
    if data.get("stat") != "OK":
        return None
    fields, rows = _find_quote_table(data)
    if not rows:
        return None

    df = pd.DataFrame(rows, columns=fields)
    out = pd.DataFrame({
        "代號": df["證券代號"].str.strip(),
        "名稱": df["證券名稱"].str.strip(),
        "成交金額": _to_number(df["成交金額"]),
        "收盤價": _to_number(df["收盤價"]),
    })
    sign = df["漲跌(+/-)"].map(_parse_sign) if "漲跌(+/-)" in df.columns else 0
    out["漲跌"] = sign * _to_number(df["漲跌價差"])
    out["date"] = pd.to_datetime(date_str)
    return out


# ===== 3. 三大法人買賣超 =====
def fetch_inst_day(date_str, wait=1):
    """某一天所有上市股票的三大法人買賣超（單位：股）；尚未公布或非交易日回傳 None"""
    data = _get_json(INST_URL, {"date": date_str, "selectType": "ALLBUT0999"}, wait)
    if data.get("stat") != "OK" or not data.get("data"):
        return None

    df = pd.DataFrame(data["data"], columns=data["fields"])
    out = pd.DataFrame({"代號": df["證券代號"].str.strip()})
    for group, cols in INST_COLUMNS.items():
        found = [c for c in cols if c in df.columns]
        if not found:
            raise ValueError(f"證交所法人資料找不到「{cols[0]}」欄位，格式可能已改變")
        total = 0
        for c in found:
            total = total + _to_number(df[c]).fillna(0)
        out[group] = total
    out["date"] = pd.to_datetime(date_str)
    return out


FETCHERS = {
    "sector": fetch_sector_day,
    "stocks": fetch_stocks_day,
    "inst": fetch_inst_day,
}


# ===== 存檔與讀檔 =====
def read_saved(name):
    """讀取每日自動更新存下來的資料；檔案不存在時回傳 None"""
    path = DATA_FILES[name]
    if not path.exists():
        return None
    df = pd.read_csv(path, encoding="utf-8-sig", dtype={"代號": str}, parse_dates=["date"])
    return df if not df.empty else None


def save(name, df):
    DATA_DIR.mkdir(exist_ok=True)
    df.to_csv(DATA_FILES[name], index=False, encoding="utf-8-sig")  # utf-8-sig：Excel 開啟不會亂碼
