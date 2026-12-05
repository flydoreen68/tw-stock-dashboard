import yfinance as yf
import matplotlib.pyplot as plt

# 1. 抓取台積電近一年的股價（台股代號後面要加 .TW）
stock = yf.Ticker("2330.TW")
df = stock.history(period="1y")

# 2. 看看資料長什麼樣子（最後 5 筆）
print(df.tail())

# 3. 簡單分析
latest_price = df["Close"].iloc[-1]
highest = df["Close"].max()
lowest = df["Close"].min()
print(f"\n最新收盤價：{latest_price:.1f}")
print(f"一年最高價：{highest:.1f}")
print(f"一年最低價：{lowest:.1f}")

# 4. 計算 20 日均線（月線）
df["MA20"] = df["Close"].rolling(20).mean()

# 5. 畫圖（圖上先用英文，避免中文字型顯示成方塊）
plt.figure(figsize=(12, 6))
plt.plot(df.index, df["Close"], label="Close")
plt.plot(df.index, df["MA20"], label="MA20")
plt.title("TSMC (2330) - 1 Year")
plt.xlabel("Date")
plt.ylabel("Price (TWD)")
plt.legend()
plt.grid(True)
plt.show()