# 📈 台股分析儀表板

以 Python + Streamlit 開發的台股分析工具，整合技術面、籌碼面與基本面資料。

> 本專案僅供學習與資料分析參考，不構成任何投資建議。

## 功能

- 🔍 輸入股票代號或名稱關鍵字搜尋（支援上市、上櫃）
- 📈 K 線圖、5／20／60 日均線、成交量
- 💰 三大法人（外資、投信、自營商）每日買賣超
- 📊 月營收與年增率、每季 EPS、毛利率

## 使用技術

| 用途 | 工具 |
|---|---|
| 網頁介面 | Streamlit |
| 資料處理 | pandas |
| 圖表 | Plotly |
| 股價資料 | yfinance |
| 籌碼與基本面資料 | FinMind API |

## 本機執行方式

1. 安裝套件
   ```
   pip install -r requirements.txt
   ```
2. 在 `.streamlit/secrets.toml` 設定 FinMind API token
   ```
   FINMIND_TOKEN = "你的token"
   ```
3. 啟動
   ```
   streamlit run app.py
   ```
   