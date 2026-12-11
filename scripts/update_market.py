"""每日自動更新：抓盤勢指標，存到 data/market.csv 與 data/business_light.csv（由 GitHub Actions 每天執行）

第一次執行會往回補約一年多的資料（年線與百分位需要）；之後每天只補最近幾天。
FinMind token 從環境變數 FINMIND_TOKEN 讀取（GitHub 的 Secrets），沒有設定也能跑，只是查詢次數上限較低。

本機執行：
    python scripts/update_market.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 讓程式找得到 utils 資料夾
from utils import market  # noqa: E402


def main():
    cfg = market.load_config()
    hist, errors = market.update_history(cfg, market.token_from_env())
    if hist is not None:
        sig = market.compute_signals(hist, cfg)
        print(f"\n資料日期 {hist.index.max():%Y-%m-%d}：盤勢分數 {sig['score']} / 6，持股上限 {sig['cap']}%")
    # 景氣燈號常常抓不到（可以手動填），不算失敗；其他指標失敗就讓 GitHub Actions 顯示紅色叉叉
    real_errors = [e for e in errors if not e.startswith("景氣燈號")]
    sys.exit(1 if real_errors or hist is None else 0)


if __name__ == "__main__":
    main()
