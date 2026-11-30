import json, os, sys, time, re, urllib.request, urllib.parse
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CAPITAL = float(os.environ.get("CAPITAL", "0") or 0)
TEST = os.environ.get("TEST_RUN", "") == "true"
STATE_FILE = "state/state.json"
MIN_JUMP = 0.15        # קפיצה של 15 נקודות בהסתברות
MIN_VOLUME = 1_000_000 # לפחות מיליון דולר הימורים
MAX_STOCK_MOVE = 1.0   # אם המניה כבר זזה 1% בכיוון - מאוחר מדי
UA = {"User-Agent": "Mozilla/5.0"}

# ---------- מפת אירועים -> מניות ----------
COMPANIES = {
    "tesla": "TSLA", "nvidia": "NVDA", "apple": "AAPL", "microsoft": "MSFT",
    "openai": "MSFT", "google": "GOOGL", "alphabet": "GOOGL", "amazon": "AMZN",
    "meta": "META", "netflix": "NFLX", "boeing": "BA", "intel": "INTC",
    "amd": "AMD", "coinbase": "COIN", "microstrategy": "MSTR", "strategy": "MSTR",
    "gamestop": "GME", "palantir": "PLTR", "disney": "DIS", "pfizer": "PFE",
    "moderna": "MRNA", "eli lilly": "LLY", "novo nordisk": "NVO", "ford": "F",
    "general motors": "GM", "rivian": "RIVN", "uber": "UBER", "spotify": "SPOT",
    "nike": "NKE", "starbucks": "SBUX", "oracle": "ORCL", "broadcom": "AVGO",
    "tsmc": "TSM", "super micro": "SMCI", "robinhood": "HOOD", "paypal": "PYPL",
    "walmart": "WMT", "costco": "COST", "unitedhealth": "UNH", "lockheed": "LMT",
    "salesforce": "CRM", "adobe": "ADBE", "snowflake": "SNOW", "shopify": "SHOP",
    "x.ai": "TSLA", "xai": "TSLA", "spacex": "TSLA", "anthropic": "AMZN",
}
NEGATIVE = ["bankrupt", "lawsuit", "sued", "fine", "ban", "recall", "resign",
            "fired", "step down", "steps down", "below", "drop", "fall", "lose",
            "delist", "antitrust", "strike", "breach", "hack", "layoff", "miss",
            "investigation", "crash", "downgrade", "out as ceo", "probe"]
POSITIVE = ["approve", "approval", "launch", "above", "beat", "record", "reach",
            "hit", "largest company", "release", "win", "deal", "partnership",
            "split", "added to", "all-time high", "ath", "surpass", "pass"]

# (מילים שחייבות להופיע, כיוון אם "כן", מניות)
THEMES = [
    (["fed", "cut"], "up", ["IWM", "XHB", "KRE"]),
    (["fed", "decrease"], "up", ["IWM", "XHB", "KRE"]),
    (["fed", "hike"], "down", ["IWM", "XHB", "KRE"]),
    (["fed", "increase"], "down", ["IWM", "XHB", "KRE"]),
    (["recession"], "down", ["SPY", "XLY"]),
    (["bitcoin", "above"], "up", ["COIN", "MSTR"]),
    (["bitcoin", "reach"], "up", ["COIN", "MSTR"]),
    (["bitcoin", "below"], "down", ["COIN", "MSTR"]),
    (["bitcoin", "dip"], "down", ["COIN", "MSTR"]),
    (["ethereum", "above"], "up", ["COIN"]),
    (["tariff", "china"], "down", ["FXI", "KWEB"]),
    (["trade deal", "china"], "up", ["FXI", "KWEB"]),
    (["iran", "strike"], "up", ["XLE", "LMT"]),
    (["oil", "above"], "up", ["XLE", "OXY"]),
    (["oil", "below"], "down", ["XLE", "OXY"]),
    (["ukraine", "ceasefire"], "down", ["LMT", "RTX", "NOC"]),
    (["russia", "ceasefire"], "down", ["LMT", "RTX", "NOC"]),
    (["ukraine", "peace"], "down", ["LMT", "RTX", "NOC"]),
    (["israel", "ceasefire"], "up", ["EIS"]),
    (["hamas", "ceasefire"], "up", ["EIS"]),
    (["gaza", "ceasefire"], "up", ["EIS"]),
    (["shutdown", "end"], "up", ["SPY"]),
    (["government", "reopen"], "up", ["SPY"]),
    (["shutdown"], "down", ["SPY"]),
    (["crypto", "bill"], "up", ["COIN", "HOOD"]),
    (["stablecoin"], "up", ["COIN", "HOOD"]),
]


def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"hist": {}, "sent": {}, "chat": None}


def save_state(s):
    os.makedirs("state", exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(s, f)


# ---------- טלגרם ----------
def chat_id(state):
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or state.get("chat")
    if cid:
        return cid
    try:
        upd = get(f"https://api.telegram.org/bot{TOKEN}/getUpdates")["result"]
        for u in reversed(upd):
            m = u.get("message") or u.get("channel_post") or {}
            if m.get("chat", {}).get("id"):
                state["chat"] = str(m["chat"]["id"])
                return state["chat"]
    except Exception as e:
        print("getUpdates error:", e)
    return None


def send(state, text):
    cid = chat_id(state)
    if not TOKEN or not cid:
        print("אין טוקן/צ'אט. שלח /start לבוט בטלגרם.\n", text)
        return
    data = urllib.parse.urlencode({"chat_id": cid, "text": text,
                                   "disable_web_page_preview": "true"}).encode()
    try:
        get(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data)
    except Exception as e:
        print("send error:", e)


# ---------- שוק החיזוי ----------
def markets():
    out = []
    for offset in (0, 100, 200):
        url = ("https://gamma-api.polymarket.com/markets?active=true&closed=false"
               f"&order=volume24hr&ascending=false&limit=100&offset={offset}")
        try:
            batch = get(url)
        except Exception as e:
            print("polymarket error:", e)
            break
        for m in batch:
            try:
                outcomes = m.get("outcomes")
                prices = m.get("outcomePrices")
                outcomes = json.loads(outcomes) if isinstance(outcomes, str) else outcomes
                prices = json.loads(prices) if isinstance(prices, str) else prices
                if not outcomes or [o.lower() for o in outcomes][:2] != ["yes", "no"]:
                    continue
                out.append({
                    "id": str(m.get("id") or m.get("conditionId")),
                    "q": m.get("question", ""),
                    "p": float(prices[0]),
                    "vol": float(m.get("volumeNum") or m.get("volume") or 0),
                    "h1": m.get("oneHourPriceChange"),
                    "slug": m.get("slug", ""),
                })
            except Exception:
                continue
    return out


def jump(state, m, now):
    """שינוי ההסתברות בשעה האחרונה."""
    h = state["hist"].setdefault(m["id"], [])
    h.append([now, m["p"]])
    h[:] = [x for x in h if now - x[0] < 2 * 3600]
    old = [x for x in h if 40 * 60 <= now - x[0] <= 80 * 60]
    if old:
        return m["p"] - old[0][1]
    try:
        return float(m["h1"]) if m["h1"] is not None else 0.0
    except Exception:
        return 0.0


def has(ql, w):
    return re.search(r"\b" + re.escape(w) + r"(s|es|ed|d)?\b", ql) is not None


def map_stocks(q):
    ql = " " + q.lower() + " "
    for words, direction, tickers in THEMES:
        if all(has(ql, w) for w in words):
            return direction, tickers
    for name, t in COMPANIES.items():
        if re.search(r"\b" + re.escape(name) + r"\b", ql):
            if any(has(ql, w) for w in NEGATIVE):
                return "down", [t]
            if any(has(ql, w) for w in POSITIVE):
                return "up", [t]
            return None, []
    return None, []


# ---------- מניות ----------
def stock(t):
    d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1mo&interval=1d")
    r = d["chart"]["result"][0]["indicators"]["quote"][0]
    hi, lo, cl = r["high"], r["low"], r["close"]
    trs = []
    for i in range(1, len(cl)):
        if None in (hi[i], lo[i], cl[i - 1]):
            continue
        trs.append(max(hi[i] - lo[i], abs(hi[i] - cl[i - 1]), abs(lo[i] - cl[i - 1])))
    atr = sum(trs[-14:]) / len(trs[-14:])
    i = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1d&interval=5m")
    c = [x for x in i["chart"]["result"][0]["indicators"]["quote"][0]["close"] if x]
    price = c[-1]
    hour_ago = c[-13] if len(c) >= 13 else c[0]
    move = (price - hour_ago) / hour_ago * 100
    return price, atr, move


def alert_text(m, dj, direction, t, price, atr, move):
    side_up = direction == "up"
    stop = price - 2 * atr if side_up else price + 2 * atr
    risk = abs(price - stop)
    target = price + 2 * risk if side_up else price - 2 * risk
    action = "🟢 לקנות" if side_up else "🔴 שורט (למכור)"
    lines = [
        f"{action}: {t}",
        f"כניסה: עכשיו, עד ${price * (1.005 if side_up else 0.995):.2f}",
        f"מחיר נוכחי: ${price:.2f}",
        f"סטופ: ${stop:.2f}",
        f"יעד: ${target:.2f} (שם מוכרים חצי, והסטופ של השאר עובר למחיר הכניסה)",
    ]
    if CAPITAL > 0:
        qty = int(CAPITAL * 0.01 / risk)
        lines.append(f"כמות: {qty} מניות (סיכון 1% מהתיק)")
    lines += [
        "",
        f"📊 האירוע: {m['q']}",
        f"ההסתברות זזה {dj * 100:+.0f} נקודות בשעה (עכשיו {m['p'] * 100:.0f}%)",
        f"המניה זזה רק {move:+.1f}% בשעה האחרונה",
        "",
        "יציאה: אם ההסתברות חוזרת אחורה, או אחרי 3 ימי מסחר.",
        f"https://polymarket.com/market/{m['slug']}" if m["slug"] else "",
        "⚠️ שיטה ניסיונית, לא ייעוץ השקעות.",
    ]
    return "\n".join(lines).strip()


def main():
    state = load_state()
    ny = datetime.now(ZoneInfo("America/New_York"))
    now = int(time.time())
    trading = ny.weekday() < 5 and (9, 35) <= (ny.hour, ny.minute) <= (15, 45)

    ms = markets()
    print(f"{len(ms)} markets, trading={trading}")
    alerts = 0
    for m in ms:
        dj = jump(state, m, now)
        if m["vol"] < MIN_VOLUME or abs(dj) < MIN_JUMP:
            continue
        direction, tickers = map_stocks(m["q"])
        if not direction:
            continue
        if dj < 0:  # ההסתברות ל"כן" ירדה -> הכיוון הפוך
            direction = "down" if direction == "up" else "up"
        if not (trading or TEST):
            continue
        for t in tickers:
            key = f"{m['id']}:{t}"
            if now - state["sent"].get(key, 0) < 24 * 3600:
                continue
            try:
                price, atr, move = stock(t)
            except Exception as e:
                print("stock error", t, e)
                continue
            if (move if direction == "up" else -move) >= MAX_STOCK_MOVE:
                continue  # המניה כבר הגיבה
            send(state, alert_text(m, dj, direction, t, price, atr, move))
            state["sent"][key] = now
            alerts += 1

    state["sent"] = {k: v for k, v in state["sent"].items() if now - v < 3 * 86400}
    if TEST:
        send(state, f"✅ הבוט מחובר ועובד.\nנסרקו {len(ms)} אירועים, נשלחו {alerts} התראות.\n"
                    "מעכשיו הוא ירוץ לבד כל 10 דקות בשעות המסחר בארה\"ב.")
    save_state(state)


if __name__ == "__main__":
    main()
