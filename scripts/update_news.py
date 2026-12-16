"""每日自動更新：抓自選標的相關新聞存到 data/news.csv，再請 Gemini 整理重點存到 data/news_summary.csv
（由 GitHub Actions 每天執行；網頁上的「立即更新」按鈕也是跑同一段程式）

要抓哪些網站 → 編輯 data/news_sites.txt
關注哪些標的 → 編輯 data/news_watchlist.txt
Gemini 金鑰   → GitHub 的 Secrets 設定 GEMINI_API_KEY；本機放在 .streamlit/secrets.toml
               沒有金鑰也能跑，只是不會產生 AI 摘要

本機執行：
    python scripts/update_news.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 讓程式找得到 utils 資料夾
from utils import news  # noqa: E402


def main():
    count, status_df = news.run_update()
    print(f"\n今天累計 {count} 則相關新聞，已存到 {news.NEWS_FILE}")

    # 全部網站都抓不到才算失敗（讓 GitHub Actions 顯示紅色叉叉）；個別網站失敗只記在狀況表
    sys.exit(1 if status_df.empty or (status_df["連結數"] == 0).all() else 0)


if __name__ == "__main__":
    main()
