"""每日自動更新：抓最近的證交所資料，存到 data 資料夾（由 GitHub Actions 每天執行）

第一次執行會補齊最近約 30 個交易日；之後每天只會抓還沒存過的日期。
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 讓程式找得到 utils 資料夾
from utils import twse  # noqa: E402

KEEP_TRADING_DAYS = 30  # 保留最近幾個交易日（網站最多用到 21 天）
LOOKBACK_DAYS = 45      # 往回檢查幾個日曆天
WAIT_SECONDS = 2        # 每次查詢間隔，避免查太快被證交所暫時封鎖


def candidate_dates():
    """台灣時間最近 LOOKBACK_DAYS 天裡的平日（週末不開盤）"""
    today = datetime.now(timezone(timedelta(hours=8))).date()
    days = [today - timedelta(days=i) for i in range(LOOKBACK_DAYS)]
    return sorted(d for d in days if d.weekday() < 5)


def update(name, fetch, dates):
    """更新一種資料；回傳 True 代表成功"""
    saved = twse.read_saved(name)
    have = set(saved["date"].dt.date) if saved is not None else set()
    if len(have) >= KEEP_TRADING_DAYS:
        # 已經存滿了，比最舊那天還早的日期就不用再抓
        dates = [d for d in dates if d > min(have)]

    new_frames, ok = [], True
    for d in dates:
        if d in have:
            continue
        try:
            df = fetch(d.strftime("%Y%m%d"), wait=WAIT_SECONDS)
        except Exception as e:
            print(f"  ❌ {d}：查詢失敗（{type(e).__name__}: {e}），先存已取得的部分")
            ok = False
            break
        if df is None:
            print(f"  ・{d}：無資料（非交易日或尚未公布）")
            continue
        new_frames.append(df)
        print(f"  ✅ {d}：{len(df)} 筆")

    if not new_frames:
        print("  沒有新資料")
        return ok

    frames = ([saved] if saved is not None else []) + new_frames
    combined = pd.concat(frames, ignore_index=True)
    keep = sorted(combined["date"].unique())[-KEEP_TRADING_DAYS:]
    combined = combined[combined["date"].isin(keep)]
    sort_cols = ["date"] + [c for c in ("類股", "代號") if c in combined.columns]
    twse.save(name, combined.sort_values(sort_cols))
    print(f"  已存檔：共 {len(keep)} 個交易日、{len(combined)} 筆")
    return ok


def main():
    dates = candidate_dates()
    all_ok = True
    for name, fetch in twse.FETCHERS.items():
        print(f"\n【{name}】")
        all_ok = update(name, fetch, dates) and all_ok
    sys.exit(0 if all_ok else 1)  # 有任何失敗，GitHub Actions 會顯示紅色叉叉並寄信通知


if __name__ == "__main__":
    main()
