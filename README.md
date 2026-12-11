# 📈 台股分析儀表板

以 Python + Streamlit 開發的台股分析工具，整合技術面、籌碼面與基本面資料。

👉 **線上展示：https://tw-stock-dashboard-flydoreen.streamlit.app/**

> 本專案僅供學習與資料分析參考，不構成任何投資建議。

![主畫面](images/main.png)

## 開發動機

我平常有在關注台股，查資料時常需要在不同網站之間切換：看股價走勢、查三大法人買賣超、再到另一個地方找月營收。因此開發這個工具，把常用的資料整合在同一個畫面中。

## 功能

**🧭 每日盤勢**
- 加權指數、費半、美元／台幣、外資買賣超、融資餘額、外資台指期未平倉、散戶小台多空比、選擇權 P/C 比、VIX、自建貪婪恐慌指數、景氣燈號，一頁看完
- 依規則換算成**盤勢分數（0～6）與持股上限**，門檻寫在 `market_config.yaml`，網頁側邊欄也能即時調整
- GitHub Actions 每個交易日晚上自動更新

**📈 個股分析**
- 🔍 輸入股票代號或名稱關鍵字搜尋（支援上市、上櫃）
- 📈 K 線圖、5／20／60 日均線、成交量
- 💰 三大法人（外資、投信、自營商）每日買賣超
- 📊 月營收與年增率、每季 EPS、毛利率

| 三大法人買賣超 | 基本面 |
|---|---|
| ![三大法人](images/institutional.png) | ![基本面](images/fundamental.png) |

## 使用技術

| 用途 | 工具 |
|---|---|
| 網頁介面 | Streamlit |
| 資料處理 | pandas |
| 圖表 | Plotly |
| 股價資料 | yfinance |
| 籌碼與基本面資料 | FinMind API |
| 部署 | Streamlit Community Cloud |

## 開發過程中解決的問題

- **月營收日期對應**：FinMind 月營收資料的 `date` 欄位是公布月份，與實際營收月份差一個月，改用 `revenue_year`、`revenue_month` 判斷，並以合併「去年同月」資料的方式計算年增率。
- **股票清單重複資料**：從興櫃轉上市（櫃）的公司在清單中會有兩筆紀錄，依日期保留最新一筆作為目前市場別，並排除查不到股價的興櫃股票。
- **上市與上櫃代號差異**：Yahoo Finance 的上市股票代號加 `.TW`、上櫃加 `.TWO`，依股票清單中的市場別自動判斷。
- **K 線圖假日空白**：將日期轉為類別軸，讓 K 線連續顯示。
- **API 金鑰管理**：使用 Streamlit secrets 與 `.gitignore` 管理 FinMind token，避免金鑰上傳到 GitHub。
- **期貨散戶多空比**：期交所只公布三大法人的未平倉，散戶部位以「全市場小台未平倉 − 三大法人淨部位」反推。
- **門檻不寫死**：盤勢分數的所有門檻放在 YAML 設定檔，資料抓取（GitHub Actions）和網頁共用同一份計算程式。
- **減少 API 呼叫**：使用 `st.cache_data` 快取查詢結果，降低 API 使用量並加快載入速度。

## 未來規劃

- [ ] 自選股觀察清單
- [ ] 多檔股票比較
- [ ] 每日自動下載資料並存入資料庫
- [ ] AI 整理每日市場摘要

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
