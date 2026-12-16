"""每日重點新聞：讀新聞來源與自選標的清單、抓新聞、篩選、合併重複、翻譯、存檔

和 market.py 一樣不依賴 Streamlit，網站和每日自動更新程式（GitHub Actions）共用。
要抓哪些網站、關注哪些標的，寫在 data/news_sites.txt 和 data/news_watchlist.txt，不寫死在程式裡。
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urljoin, urlparse

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SITES_FILE = DATA_DIR / "news_sites.txt"          # 新聞來源清單
WATCHLIST_FILE = DATA_DIR / "news_watchlist.txt"  # 自選標的清單
NEWS_FILE = DATA_DIR / "news.csv"                 # 每日新聞（自動更新產生）
SUMMARY_FILE = DATA_DIR / "news_summary.csv"      # 每日 AI 重點摘要（自動更新產生）
SECRETS_FILE = ROOT / ".streamlit" / "secrets.toml"
STATUS_FILE = DATA_DIR / "news_status.csv"        # 各網站最近一次抓取狀況

KEEP_DAYS = 30              # news.csv 只保留最近幾天，避免檔案越來越大
MIN_TITLE_LENGTH = 8        # 太短的連結文字（例如「首頁」「更多」）不當作新聞標題
SIMILARITY_THRESHOLD = 0.75 # 兩個標題相似度超過這個值，就視為同一則新聞
REQUEST_DELAY = 2           # 每抓完一個網站停幾秒，避免對網站造成負擔
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}
COLUMNS = ["日期", "標的", "標題", "中文標題", "網址", "來源", "其他來源"]


TAIPEI = timezone(timedelta(hours=8))
MIN_REFRESH_MINUTES = 10    # 頁面上的「立即更新」按鈕：距離上次更新至少要隔幾分鐘


def taipei_today():
    return datetime.now(TAIPEI).date()


def now_text():
    return datetime.now(TAIPEI).strftime("%Y-%m-%d %H:%M")


# ---------- 讀設定檔 ----------

def _read_config_lines(path):
    """讀文字檔，略過空行和 # 開頭的註解行"""
    lines = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


def load_sites():
    """回傳 [(網站名稱, 網址), ...]"""
    sites = []
    for line in _read_config_lines(SITES_FILE):
        if "|" in line:
            name, url = [part.strip() for part in line.split("|", 1)]
        else:  # 只寫網址也可以，用網域當名稱
            url, name = line, urlparse(line).netloc
        sites.append((name, url))
    return sites


def load_watchlist():
    """回傳 {'2330 台積電': ['2330', '台積電', 'TSMC'], ...}"""
    watchlist = {}
    for line in _read_config_lines(WATCHLIST_FILE):
        keywords = line.split()
        watchlist[" ".join(keywords[:2])] = keywords  # 代號 + 名稱當顯示名稱
    return watchlist


# ---------- 抓網頁 & 解析 ----------

def fetch_html(url):
    """抓網頁原始碼；失敗回傳 (None, 錯誤訊息)，不讓整支程式中斷"""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding  # 避免中文變亂碼
        return resp.text, ""
    except requests.RequestException as e:
        return None, str(e)


def extract_links(html, base_url):
    """從網頁中找出所有『看起來像新聞標題』的連結"""
    from bs4 import BeautifulSoup  # 只有抓新聞時才需要，網站顯示頁面不用安裝
    soup = BeautifulSoup(html, "html.parser")
    links, seen = [], set()
    for a in soup.find_all("a", href=True):
        title = " ".join(a.get_text().split())
        if len(title) < MIN_TITLE_LENGTH:
            continue
        url = urljoin(base_url, a["href"])  # 相對網址轉成完整網址
        if url not in seen:
            seen.add(url)
            links.append({"title": title, "url": url})
    return links


# ---------- 篩選 & 合併 ----------

def keyword_in_title(keyword, title):
    """
    中文關鍵字直接比對；英文／數字關鍵字不分大小寫，而且要是完整的字
    （避免 gold 誤判 Goldman Sachs、ETH 誤判 Ethernet）
    """
    if keyword.isascii():
        pattern = rf"(?<![A-Za-z0-9]){re.escape(keyword)}(?![A-Za-z0-9])"
        return re.search(pattern, title, re.IGNORECASE) is not None
    return keyword in title


def match_targets(title, watchlist):
    """回傳這個標題提到哪些自選標的"""
    return [label for label, keywords in watchlist.items()
            if any(keyword_in_title(kw, title) for kw in keywords)]


def merge_duplicates(news_list):
    """標題很像的新聞合併成一則，保留所有來源"""
    merged = []
    for news in news_list:
        for existing in merged:
            if SequenceMatcher(None, news["title"], existing["title"]).ratio() >= SIMILARITY_THRESHOLD:
                existing["sources"].append((news["site"], news["url"]))
                for t in news["targets"]:
                    if t not in existing["targets"]:
                        existing["targets"].append(t)
                break
        else:
            merged.append({"title": news["title"], "targets": list(news["targets"]),
                           "sources": [(news["site"], news["url"])]})
    return merged


# ---------- 翻譯 ----------

def has_chinese(text):
    return re.search(r"[一-鿿]", text) is not None


TRANSLATE_CHUNK_CHARS = 3000  # 每次送給 Google 的字數上限（官方上限 5000，留點空間）
TRANSLATE_RETRY_WAIT = 30     # 被限流時等幾秒再試一次


def _chunks(titles, limit):
    """把標題分批，每批合計不超過 limit 個字"""
    batch, size = [], 0
    for t in titles:
        if batch and size + len(t) + 1 > limit:
            yield batch
            batch, size = [], 0
        batch.append(t)
        size += len(t) + 1
    if batch:
        yield batch


def _translate_batch(translator, batch):
    """一批標題用換行接成一段，只送一次請求；回傳 {原文: 中文}"""
    result = translator.translate("\n".join(batch))
    lines = [line.strip() for line in (result or "").split("\n") if line.strip()]
    if len(lines) != len(batch):  # 行數對不上就不硬配，避免翻譯對錯標題
        raise ValueError(f"翻譯結果 {len(lines)} 行，原文 {len(batch)} 行，對不起來")
    return dict(zip(batch, lines))


def translate_titles(merged, known=None):
    """
    沒有中文字的標題（國外網站）翻成繁體中文，存在 n['title_zh']
    - known：之前已經翻過的 {原文: 中文}，同一天重跑就不用再翻
    - 多則標題合併成一次請求送出，避免被 Google 限流
    - 沒裝 deep-translator 或翻譯失敗，就保留原文，不影響其他功能
    """
    known = known or {}
    todo = []
    for n in merged:
        if has_chinese(n["title"]):
            continue
        if known.get(n["title"]):
            n["title_zh"] = known[n["title"]]
        elif n["title"] not in todo:
            todo.append(n["title"])
    if not todo:
        return
    try:
        from deep_translator import GoogleTranslator
    except ImportError:
        print("（未安裝 deep-translator，英文標題不翻譯）")
        return

    translator = GoogleTranslator(source="auto", target="zh-TW")
    print(f"翻譯 {len(todo)} 則外文標題…")
    translated = {}
    for batch in _chunks(todo, TRANSLATE_CHUNK_CHARS):
        for attempt in (1, 2):
            try:
                translated.update(_translate_batch(translator, batch))
                break
            except Exception as e:
                if attempt == 1:
                    print(f"  ⚠ 翻譯暫時失敗，{TRANSLATE_RETRY_WAIT} 秒後重試（{str(e)[:60]}）")
                    time.sleep(TRANSLATE_RETRY_WAIT)
                else:
                    print(f"  ✗ 這批 {len(batch)} 則翻譯失敗，先保留原文")
        time.sleep(1)
    for n in merged:
        if n["title"] in translated:
            n["title_zh"] = translated[n["title"]]
    print(f"  ✓ 翻譯完成 {len(translated)} / {len(todo)} 則")


# ---------- 主流程 & 存檔 ----------

def collect_today():
    """抓所有網站，回傳 (今天的新聞 DataFrame, 各網站狀況 DataFrame)"""
    sites, watchlist = load_sites(), load_watchlist()
    print(f"共 {len(sites)} 個網站、{len(watchlist)} 個自選標的\n")

    all_news, status = [], []
    for i, (name, url) in enumerate(sites):
        print(f"[{i + 1}/{len(sites)}] {name}")
        html, error = fetch_html(url)
        links = extract_links(html, url) if html else []
        hits = 0
        for link in links:
            targets = match_targets(link["title"], watchlist)
            if targets:
                all_news.append({**link, "site": name, "targets": targets})
                hits += 1
        print(f"  {'✗ ' + error if error else '✓'} {len(links)} 則連結，相關 {hits} 則")
        status.append({"更新時間": now_text(), "來源": name, "網址": url,
                       "連結數": len(links), "相關新聞數": hits, "錯誤": error})
        if i < len(sites) - 1:
            time.sleep(REQUEST_DELAY)

    merged = merge_duplicates(all_news)
    old = read_news()  # 之前翻過的標題直接沿用，不重複翻譯
    known = {} if old is None else dict(zip(old["標題"], old["中文標題"]))
    translate_titles(merged, known)

    today = taipei_today().isoformat()
    rows = []
    for n in merged:
        first_site, first_url = n["sources"][0]
        others = "、".join(site for site, _ in n["sources"][1:])
        for target in n["targets"]:  # 一則新聞提到兩個標的，兩邊都會列出
            rows.append({"日期": today, "標的": target, "標題": n["title"],
                         "中文標題": n.get("title_zh", ""), "網址": first_url,
                         "來源": first_site, "其他來源": others})
    return pd.DataFrame(rows, columns=COLUMNS), pd.DataFrame(status)


def save(today_df, status_df):
    """併入 data/news.csv（同一天重跑不會重複），只保留最近 KEEP_DAYS 天"""
    old = read_news()
    df = today_df if old is None else pd.concat([old, today_df], ignore_index=True)
    df = df.drop_duplicates(subset=["日期", "標的", "網址"], keep="last")
    cutoff = (taipei_today() - timedelta(days=KEEP_DAYS)).isoformat()
    df = df[df["日期"] >= cutoff].sort_values(["日期", "標的"], ascending=[False, True])
    df.to_csv(NEWS_FILE, index=False, encoding="utf-8-sig")
    status_df.to_csv(STATUS_FILE, index=False, encoding="utf-8-sig")
    return df


# ---------- AI 重點摘要（Gemini）----------

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"  # 可用 GEMINI_MODEL 改成其他模型
MAX_TITLES_PER_TARGET = 40                     # 每個標的最多送幾則標題給 AI，避免太長
OVERALL = "整體"                                # 摘要表裡「今日整體重點」用的標的名稱

PROMPT = """你是財經新聞編輯。以下是今天（{day}）從多個新聞網站抓到的標題，已依關注標的分組。
請只根據這些標題整理重點，用繁體中文（台灣用語）：

1. "整體"：今天市場最重要的 3～5 個重點
2. "標的"：每個標的各 2～4 個重點；新聞很少的標的，1 個重點也可以

規則：
- 每個重點一句話，30 字以內，把意思相同的新聞合併成一點
- 只寫標題裡有的資訊，不要自己補數字或推測原因
- 客觀陳述，不要給買進、賣出等投資建議
- 只回傳 JSON，格式：{{"整體": ["重點", ...], "標的": {{"標的名稱": ["重點", ...]}}}}
  標的名稱必須和下面的分組名稱一模一樣

{news}"""


def _read_secret(name):
    """先讀環境變數（GitHub Actions 的 Secrets），沒有再讀本機的 .streamlit/secrets.toml"""
    value = os.environ.get(name, "")
    if value or not SECRETS_FILE.exists():
        return value
    try:
        import tomllib
        return str(tomllib.loads(SECRETS_FILE.read_text(encoding="utf-8")).get(name, ""))
    except Exception:
        return ""


def _ask_gemini(prompt, api_key, model):
    """呼叫 Gemini，回傳解析好的 JSON；被限流或伺服器忙碌時等一下重試一次"""
    url = GEMINI_URL.format(model=model)
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
    }
    for attempt in (1, 2):
        resp = requests.post(url, json=body, timeout=120,
                             headers={"x-goog-api-key": api_key})
        if resp.status_code in (429, 500, 503) and attempt == 1:
            print(f"  ⚠ Gemini 暫時忙碌（{resp.status_code}），30 秒後重試")
            time.sleep(30)
            continue
        resp.raise_for_status()
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)


def summarize(today_df, api_key=None, model=None):
    """
    把今天的新聞標題交給 Gemini 整理重點，回傳 DataFrame（日期, 標的, 摘要）
    沒有設定 GEMINI_API_KEY 或呼叫失敗時回傳 None，新聞清單照常存檔
    """
    if today_df.empty:
        return None
    api_key = api_key or _read_secret("GEMINI_API_KEY")
    if not api_key:
        print("（沒有設定 GEMINI_API_KEY，略過 AI 重點摘要）")
        return None
    model = model or _read_secret("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL

    blocks = []
    for target, group in today_df.groupby("標的", sort=False):
        titles = [zh or en for zh, en in zip(group["中文標題"], group["標題"])]
        titles = list(dict.fromkeys(titles))[:MAX_TITLES_PER_TARGET]
        blocks.append(f"【{target}】\n" + "\n".join(f"- {t}" for t in titles))
    day = today_df["日期"].iloc[0]
    prompt = PROMPT.format(day=day, news="\n\n".join(blocks))

    print(f"\n請 Gemini（{model}）整理重點…")
    try:
        result = _ask_gemini(prompt, api_key, model)
    except Exception as e:
        print(f"  ✗ AI 摘要失敗，這次先略過：{str(e)[:150]}")
        return None

    def as_text(points):
        if isinstance(points, str):
            points = [points]
        return "\n".join(f"- {p.strip()}" for p in points if str(p).strip())

    rows = [{"日期": day, "標的": OVERALL, "摘要": as_text(result.get("整體", []))}]
    for target, points in (result.get("標的") or {}).items():
        if target in set(today_df["標的"]):  # 只收名稱對得上的，避免 AI 自己生出新分組
            rows.append({"日期": day, "標的": target, "摘要": as_text(points)})
    print(f"  ✓ 完成整體重點與 {len(rows) - 1} 個標的的摘要")
    return pd.DataFrame(rows)


def save_summary(summary_df):
    """存到 data/news_summary.csv：同一天重跑會覆蓋當天摘要，只保留最近 KEEP_DAYS 天"""
    if summary_df is None or summary_df.empty:
        return
    old = read_summary()
    if old is not None:
        old = old[~old["日期"].isin(summary_df["日期"])]
        summary_df = pd.concat([summary_df, old], ignore_index=True)
    cutoff = (taipei_today() - timedelta(days=KEEP_DAYS)).isoformat()
    summary_df = summary_df[summary_df["日期"] >= cutoff].sort_values("日期", ascending=False)
    summary_df.to_csv(SUMMARY_FILE, index=False, encoding="utf-8-sig")


def read_summary():
    if not SUMMARY_FILE.exists():
        return None
    return pd.read_csv(SUMMARY_FILE, dtype=str, encoding="utf-8-sig").fillna("")


# ---------- 一次跑完整個更新（每日自動更新程式和頁面按鈕共用）----------

def run_update(api_key=None, model=None):
    """抓新聞 → 存檔 → 用『今天累積的全部新聞』請 AI 整理重點 → 存檔；回傳 (今天新聞數, 各網站狀況)"""
    today_df, status_df = collect_today()
    all_df = save(today_df, status_df)
    today_all = all_df[all_df["日期"] == taipei_today().isoformat()]  # 包含今天稍早抓到、現在已下架的新聞
    save_summary(summarize(today_all, api_key, model))
    return today_all["標題"].nunique(), status_df


def last_update():
    """最後一次更新的時間（datetime，台北時間）；沒有資料回傳 None"""
    if not STATUS_FILE.exists():
        return None
    status = read_status()
    if status is not None and "更新時間" in status and status["更新時間"].any():
        return datetime.strptime(status["更新時間"].max(), "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI)
    return datetime.fromtimestamp(STATUS_FILE.stat().st_mtime, TAIPEI)  # 舊格式沒有時間欄位


def minutes_since_update():
    t = last_update()
    return None if t is None else (datetime.now(TAIPEI) - t).total_seconds() / 60


def read_news():
    if not NEWS_FILE.exists():
        return None
    return pd.read_csv(NEWS_FILE, dtype=str, encoding="utf-8-sig").fillna("")


def read_status():
    if not STATUS_FILE.exists():
        return None
    return pd.read_csv(STATUS_FILE, encoding="utf-8-sig").fillna("")
