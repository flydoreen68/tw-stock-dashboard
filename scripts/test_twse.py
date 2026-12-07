"""測試：這台機器能不能連到證交所，並取得網站需要的三種資料"""
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

TESTS = {
    "類股成交量值": ("https://www.twse.com.tw/rwd/zh/afterTrading/BFIAMU", {}),
    "個股收盤行情": ("https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX", {"type": "ALLBUT0999"}),
    "三大法人買賣超": ("https://www.twse.com.tw/rwd/zh/fund/T86", {"selectType": "ALLBUT0999"}),
}


def last_weekday():
    """以台灣時間計算，取前一個平日（避開今天資料可能還沒公布）"""
    day = datetime.now(timezone(timedelta(hours=8))) - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.strftime("%Y%m%d")


date_str = last_weekday()
print(f"測試日期：{date_str}\n")
all_ok = True

for name, (url, params) in TESTS.items():
    resp = None
    try:
        resp = requests.get(
            url,
            params={**params, "date": date_str, "response": "json"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
        )
        data = resp.json()
        rows = len(data.get("data") or []) + sum(len(t.get("data", [])) for t in data.get("tables", []))
        print(f"✅ {name}：HTTP {resp.status_code}，stat={data.get('stat')}，共 {rows} 筆")
    except Exception as e:
        all_ok = False
        print(f"❌ {name}：失敗（{type(e).__name__}）")
        if resp is not None:
            print(f"   HTTP {resp.status_code}，回應開頭：{resp.text[:150]!r}")
    time.sleep(2)

sys.exit(0 if all_ok else 1)
