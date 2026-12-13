import json, os, time, re, urllib.request, urllib.parse
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
import chart

TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CAPITAL = float(os.environ.get("CAPITAL", "0") or 0)
TEST = os.environ.get("TEST_RUN", "") == "true"
STATE_FILE = "state/state.json"   # היסטוריית הסתברויות (זיכרון קצר)
JOURNAL = "journal.json"          # יומן עסקאות ולמידה (נשמר במאגר)
METHODS = {"poly": "🎲 פולימרקט", "chart": "📈 גרפית", "chart_early": "📈 גרפית מוקדמת", "panic": "🛟 קנייה אחרי פאניקה"}
PANIC_DROP = -2.0     # ירידת QQQ ביום אחד שמפעילה את השיטה (נבדק על 10 שנים)
PANIC_STOP_ATR = 3.0  # סטופ הגנה רחוק – נבדק: כמעט לא פוגע ברווח, עוצר קריסה מתמשכת
MIN_VOLUME = 1_000_000
MAX_STOCK_MOVE = 1.0
UA = {"User-Agent": "Mozilla/5.0"}
NY = ZoneInfo("America/New_York")
USD = "$"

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


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def save(path, obj):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


# ---------- טלגרם ----------
def chat_id(j):
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or j.get("chat")
    if cid:
        return cid
    try:
        for u in reversed(get(f"https://api.telegram.org/bot{TOKEN}/getUpdates")["result"]):
            m = u.get("message") or u.get("channel_post") or {}
            if m.get("chat", {}).get("id"):
                j["chat"] = str(m["chat"]["id"])
                return j["chat"]
    except Exception as e:
        print("getUpdates error:", e)
    return None


def send(j, text):
    cid = chat_id(j)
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
                out.append({"id": str(m.get("id") or m.get("conditionId")),
                            "q": m.get("question", ""), "p": float(prices[0]),
                            "vol": float(m.get("volumeNum") or m.get("volume") or 0),
                            "h1": m.get("oneHourPriceChange"), "slug": m.get("slug", "")})
            except Exception:
                continue
    return out


def jump(state, m, now):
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
    """מחזיר (כיוון, מניות, קטגוריה)."""
    ql = " " + q.lower() + " "
    for words, direction, tickers in THEMES:
        if all(has(ql, w) for w in words):
            return direction, tickers, "נושא: " + " + ".join(words)
    for name, t in COMPANIES.items():
        if re.search(r"\b" + re.escape(name) + r"\b", ql):
            if any(has(ql, w) for w in NEGATIVE):
                return "down", [t], "חברה: " + t + " שלילי"
            if any(has(ql, w) for w in POSITIVE):
                return "up", [t], "חברה: " + t + " חיובי"
            return None, [], ""
    return None, [], ""


# ---------- מניות ----------
def daily_bars(t):
    d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1mo&interval=1d")
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    bars = []
    for i, ts in enumerate(r["timestamp"]):
        if None in (q["high"][i], q["low"][i], q["close"][i]):
            continue
        day = datetime.fromtimestamp(ts, NY).date().isoformat()
        bars.append((day, q["high"][i], q["low"][i], q["close"][i]))
    return bars


def daily_ohlc(t, rng="1mo"):
    d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range={rng}&interval=1d")
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    out = []
    for i, ts in enumerate(r["timestamp"]):
        v = (q["open"][i], q["high"][i], q["low"][i], q["close"][i])
        if None in v:
            continue
        out.append((datetime.fromtimestamp(ts, NY).date().isoformat(),) + v)
    return out


def panic_check(today):
    """אחרי הסגירה: האם QQQ נפל היום 2% ויותר. מחזיר (ירידה, סגירה, ATR) או None."""
    b = daily_ohlc("QQQ", "3mo")
    if len(b) < 16 or b[-1][0] != today:
        return None
    drop = (b[-1][4] / b[-2][4] - 1) * 100
    tr = [max(b[k][2] - b[k][3], abs(b[k][2] - b[k-1][4]), abs(b[k][3] - b[k-1][4])) for k in range(len(b) - 14, len(b))]
    return drop, b[-1][4], sum(tr) / 14


def panic_text(drop, close, atr):
    stop_dist = atr * PANIC_STOP_ATR
    lines = [
        "🛟 שיטה: קנייה אחרי פאניקה",
        f"נאסד\"ק 100 (QQQ) נפל היום {abs(drop):.1f}%.",
        "",
        "👈 מה לעשות: לקנות QQQ מחר בפתיחה (16:30 שעון ישראל).",
        f"סגירה היום: {USD}{close:.2f}",
        f"🛑 סטופ הגנה: {USD}{stop_dist:.2f} מתחת למחיר הקנייה (בערך {USD}{close - stop_dist:.2f})",
        "🎯 אין יעד – יוצאים בסגירה אחרי 10 ימי מסחר.",
    ]
    if CAPITAL:
        qty = min(int(CAPITAL * 0.01 / stop_dist), int(CAPITAL / (close * 1.005)))
        lines.append(f"כמות: {qty} יחידות (סיכון 1% מהתיק)")
    lines += ["", "📊 ב-10 שנים: 170 מקרים, 63% הצלחה, ממוצע +1.1% לעסקה (רגיל: +0.7%).",
              "⚠️ יתרון קטן, נבדק בעשור עולה. בשוק דובי ממושך יכול להיכשל.",
              "🕒 לבצע במסחר הרגיל בלבד (16:30–23:00), סטופ פעיל רק בשעות הרגילות."]
    return "\n".join(lines)


def stock(t):
    bars = daily_bars(t)
    trs = [max(b[1] - b[2], abs(b[1] - a[3]), abs(b[2] - a[3])) for a, b in zip(bars, bars[1:])]
    atr = sum(trs[-14:]) / len(trs[-14:])
    i = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1d&interval=5m")
    c = [x for x in i["chart"]["result"][0]["indicators"]["quote"][0]["close"] if x]
    price = c[-1]
    hour_ago = c[-13] if len(c) >= 13 else c[0]
    return price, atr, (price - hour_ago) / hour_ago * 100


def levels(direction, price, atr):
    up = direction == "up"
    stop = price - 2 * atr if up else price + 2 * atr
    risk = abs(price - stop)
    target = price + 2 * risk if up else price - 2 * risk
    return stop, target, risk


def alert_text(m, dj, direction, t, price, atr, move):
    up = direction == "up"
    stop, target, risk = levels(direction, price, atr)
    lines = ["🎲 שיטה: פולימרקט (גשר ההסתברויות)",
             f"{'🟢 לקנות' if up else '🔴 שורט (למכור)'}: {t}",
             f"כניסה: עכשיו, עד {USD}{price * (1.005 if up else 0.995):.2f}",
             f"מחיר נוכחי: {USD}{price:.2f}",
             f"סטופ: {USD}{stop:.2f}",
             f"יעד: {USD}{target:.2f} (שם מוכרים חצי, והסטופ של השאר עובר למחיר הכניסה)"]
    if CAPITAL > 0:
        lines.append(f"כמות: {int(CAPITAL * 0.01 / risk)} מניות (סיכון 1% מהתיק)")
    lines += ["", f"📊 האירוע: {m['q']}",
              f"ההסתברות זזה {dj * 100:+.0f} נקודות בשעה (עכשיו {m['p'] * 100:.0f}%)",
              f"המניה זזה רק {move:+.1f}% בשעה האחרונה", "",
              "יציאה: אם ההסתברות חוזרת אחורה, או אחרי 3 ימי מסחר.",
              "🕒 לבצע במסחר הרגיל בלבד (16:30–23:00), סטופ פעיל רק בשעות הרגילות.",
              f"https://polymarket.com/market/{m['slug']}" if m["slug"] else "",
              "⚠️ שיטה ניסיונית, לא ייעוץ השקעות."]
    return "\n".join(lines).strip()


# ---------- בדיקת תוצאות ----------
def evaluate(tr, today):
    """סוגר עסקה אם נגעה בסטופ/יעד, או אחרי 3 ימי מסחר."""
    try:
        bars = [b for b in daily_bars(tr["t"]) if b[0] >= tr["date"] and b[0] <= today]
    except Exception as e:
        print("eval error", tr["t"], e)
        return
    if tr.get("wait_open"):
        try:
            nxt = [b for b in daily_ohlc(tr["t"]) if b[0] > tr["date"] and b[0] <= today]
        except Exception as e:
            print("eval error", tr["t"], e)
            return
        if not nxt:
            return
        o = nxt[0][1]
        tr.update(entry=round(o, 2), stop=round(o - tr["atr"] * PANIC_STOP_ATR, 2),
                  target=round(o * 10, 2), date=nxt[0][0])
        tr.pop("wait_open")
        bars = [b for b in bars if b[0] >= tr["date"]]
    up = tr["dir"] == "up"
    for n, (day, hi, lo, cl) in enumerate(bars):
        hit_stop = lo <= tr["stop"] if up else hi >= tr["stop"]
        hit_target = hi >= tr["target"] if up else lo <= tr["target"]
        if hit_stop:
            ex, st = tr["stop"], "loss"
        elif hit_target:
            ex, st = tr["target"], "win"
        elif n >= tr.get("days", 3):
            ex = cl
            st = "win" if (cl > tr["entry"]) == up else "loss"
        else:
            continue
        tr.update(status=st, exit=round(ex, 2), closed=day,
                  pct=round((ex - tr["entry"]) / tr["entry"] * 100 * (1 if up else -1), 2))
        return
    if bars:
        last = bars[-1][3]
        tr["now_pct"] = round((last - tr["entry"]) / tr["entry"] * 100 * (1 if up else -1), 2)


def stats(trades):
    closed = [t for t in trades if t["status"] in ("win", "loss")]
    wins = sum(t["status"] == "win" for t in closed)
    rate = wins / len(closed) * 100 if closed else 0
    avg = sum(t["pct"] for t in closed) / len(closed) if closed else 0
    return len(closed), wins, rate, avg


def daily_report(j, today):
    trades = j["trades"]
    for tr in trades:
        if tr["status"] == "open":
            evaluate(tr, today)
    new = [t for t in trades if t["date"] == today]
    closed_today = [t for t in trades if t["status"] != "open" and not t.get("reported")]
    for t in closed_today:
        t["reported"] = True
    n, wins, rate, avg = stats(trades)
    lines = [f"📊 סיכום יום {today[8:10]}/{today[5:7]}",
             f"התראות היום: {len(new)} (פולימרקט {sum(t.get('method', 'poly') == 'poly' for t in new)}, "
             f"גרפית {sum(t.get('method', '').startswith('chart') for t in new)})"]
    if closed_today:
        w = sum(t["status"] == "win" for t in closed_today)
        lines.append(f"נסגרו מאז הדוח הקודם: {len(closed_today)} (✅ {w} / ❌ {len(closed_today) - w})")
        for t in closed_today:
            lines.append(f"  {'✅' if t['status'] == 'win' else '❌'} {t['t']} {t['pct']:+.1f}% ({METHODS[t.get('method', 'poly')]})")
    opens = [t for t in trades if t["status"] == "open"]
    if opens:
        lines.append("פתוחות:")
        for t in opens:
            lines.append(f"  {t['t']} ({'קנייה' if t['dir'] == 'up' else 'שורט'}, {METHODS[t.get('method', 'poly')]}) {t.get('now_pct', 0):+.1f}%")
    if n:
        lines.append(f"\n🎯 אחוז הצלחה מצטבר: {rate:.0f}% ({wins} מתוך {n} עסקאות שנסגרו)")
        lines.append(f"רווח/הפסד ממוצע לעסקה: {avg:+.1f}%")
        for meth, name in METHODS.items():
            mn, mw, mr, ma = stats([t for t in trades if t.get("method", "poly") == meth])
            if mn:
                lines.append(f"  {name}: {mr:.0f}% ({mw}/{mn}), ממוצע {ma:+.1f}%")
    else:
        lines.append("\nעוד אין עסקאות שנסגרו, אז אין אחוז הצלחה.")
    return "\n".join(lines)


def weekly_learn(j):
    """לומד: משתיק קטגוריות שנכשלות, ומכוון את סף הקפיצה."""
    trades = j["trades"]
    p = j["params"]
    changes = []
    by = {}
    for t in trades:
        if t["status"] in ("win", "loss"):
            by.setdefault(t["key"], []).append(t)
    lines = ["🧠 למידה שבועית", ""]
    for k, ts in sorted(by.items(), key=lambda x: -len(x[1])):
        n, w, r, a = stats(ts)
        lines.append(f"{k}: {r:.0f}% הצלחה ({w}/{n}), ממוצע {a:+.1f}%")
        if n >= 8 and r < 40 and k not in j["muted"]:
            j["muted"].append(k)
            changes.append(f"הושתק: {k} (רק {r:.0f}% הצלחה)")
    n, w, r, a = stats(trades)
    old = p["min_jump"]
    if n >= 15 and r < 45:
        p["min_jump"] = round(min(0.30, old + 0.02), 2)
    elif n >= 15 and r > 60:
        p["min_jump"] = round(max(0.10, old - 0.01), 2)
    if p["min_jump"] != old:
        changes.append(f"סף הקפיצה שונה: {old * 100:.0f} ← {p['min_jump'] * 100:.0f} נקודות")
    if not by:
        lines.append("עוד אין מספיק עסקאות שנסגרו כדי ללמוד.")
    lines += ["", "שינויים השבוע:"] + (changes or ["אין. צריך עוד נתונים כדי לשנות משהו בלי לנחש."])
    j["log"].append({"week": date.today().isoformat(), "changes": changes})
    return "\n".join(lines)


def main():
    state = load(STATE_FILE, {"hist": {}, "sent": {}})
    j = load(JOURNAL, {})
    j.setdefault("trades", []); j.setdefault("muted", []); j.setdefault("log", [])
    j.setdefault("params", {"min_jump": 0.15}); j.setdefault("chat", state.get("chat"))
    ny = datetime.now(NY)
    today = ny.date().isoformat()
    now = int(time.time())
    hm = (ny.hour, ny.minute)
    weekday = ny.weekday() < 5
    if weekday and hm >= (9, 45):
        # חגים בארה"ב: אם אין היום נר יומי של SPY, הבורסה סגורה ולא סורקים
        od = state.setdefault("open_day", {})
        if today not in od:
            try:
                d = get("https://query1.finance.yahoo.com/v8/finance/chart/SPY?range=5d&interval=1d")
                last = d["chart"]["result"][0]["timestamp"][-1]
                od[today] = datetime.fromtimestamp(last, NY).date().isoformat() == today
            except Exception as e:
                print("open-day check error:", e)
        state["open_day"] = {k: v for k, v in od.items() if k >= today}
        if od.get(today) is False:
            print("market closed today (holiday)")
            weekday = False
    trading = weekday and (9, 35) <= hm <= (15, 45)

    ms = markets()
    print(f"{len(ms)} markets, trading={trading}, min_jump={j['params']['min_jump']}")
    alerts = 0
    for m in ms:
        dj = jump(state, m, now)
        if m["vol"] < MIN_VOLUME or abs(dj) < j["params"]["min_jump"]:
            continue
        direction, tickers, key = map_stocks(m["q"])
        if not direction or key in j["muted"]:
            continue
        if dj < 0:
            direction = "down" if direction == "up" else "up"
        if not (trading or TEST):
            continue
        for t in tickers:
            sk = f"{m['id']}:{t}"
            if now - state["sent"].get(sk, 0) < 24 * 3600:
                continue
            try:
                price, atr, move = stock(t)
            except Exception as e:
                print("stock error", t, e)
                continue
            if (move if direction == "up" else -move) >= MAX_STOCK_MOVE:
                continue
            send(j, alert_text(m, dj, direction, t, price, atr, move))
            stop, target, _ = levels(direction, price, atr)
            j["trades"].append({"t": t, "dir": direction, "key": key, "q": m["q"],
                                "method": "poly", "days": 3,
                                "entry": round(price, 2), "stop": round(stop, 2),
                                "target": round(target, 2), "date": today, "status": "open"})
            state["sent"][sk] = now
            alerts += 1

    chart_found = None
    if weekday and (10, 30) <= hm <= (11, 15) and j.get("last_chart_early") != today and not TEST:
        frac = ((ny.hour - 9) * 60 + ny.minute - 30) / 390
        open_t = {t["t"] for t in j["trades"] if t["status"] == "open"}
        picks = chart.scan(get, skip=open_t, frac=frac, early=True)
        j["last_chart_early"] = today
        if "גרפי: פריצה מוקדמת" not in j["muted"]:
            for r in picks:
                send(j, chart.alert_text(r, CAPITAL, early=True))
                j["trades"].append({"t": r["t"], "dir": "up", "key": "גרפי: פריצה מוקדמת",
                                    "q": "פריצה גרפית מוקדמת", "method": "chart_early", "days": 10,
                                    "entry": r["price"], "stop": r["stop"],
                                    "target": r["target"], "date": today, "status": "open"})
                alerts += 1
    if (weekday and (15, 15) <= hm <= (15, 55) and j.get("last_chart") != today) or TEST:
        open_t = {t["t"] for t in j["trades"] if t["status"] == "open"}
        picks = chart.scan(get, skip=open_t)
        chart_found = len(picks)
        if not TEST:
            j["last_chart"] = today
            if "גרפי: פריצה" not in j["muted"]:
                for r in picks:
                    send(j, chart.alert_text(r, CAPITAL))
                    j["trades"].append({"t": r["t"], "dir": "up", "key": "גרפי: פריצה",
                                        "q": "פריצה גרפית", "method": "chart", "days": 10,
                                        "entry": r["price"], "stop": r["stop"],
                                        "target": r["target"], "date": today, "status": "open"})
                    alerts += 1

    if weekday and hm >= (16, 5) and j.get("last_panic") != today and not TEST:
        try:
            p = panic_check(today)
            if p:
                j["last_panic"] = today
                drop, close, atr = p
                print(f"QQQ today {drop:+.2f}%")
                if drop <= PANIC_DROP and "פאניקה" not in j["muted"]:
                    send(j, panic_text(drop, close, atr))
                    j["trades"].append({"t": "QQQ", "dir": "up", "key": "פאניקה", "q": f"QQQ {drop:.1f}%",
                                        "method": "panic", "days": 9, "wait_open": True, "atr": round(atr, 2),
                                        "entry": round(close, 2), "stop": round(close - atr * PANIC_STOP_ATR, 2),
                                        "target": round(close * 10, 2), "date": today, "status": "open"})
                    alerts += 1
        except Exception as e:
            print("panic error:", e)

    if weekday and hm >= (16, 5) and j.get("last_daily") != today:
        send(j, daily_report(j, today))
        j["last_daily"] = today
        if ny.weekday() == 4:
            send(j, weekly_learn(j))

    state["sent"] = {k: v for k, v in state["sent"].items() if now - v < 3 * 86400}
    if TEST:
        n, w, r, a = stats(j["trades"])
        send(j, f"✅ הבוט מחובר ועובד.\n🎲 פולימרקט: נסרקו {len(ms)} אירועים, נשלחו {alerts} התראות.\n"
                f"📈 גרפית: נסרקו {chart.LAST_COUNT} מניות, {chart_found} עומדות בתנאי הפריצה עכשיו "
                "(בבדיקה לא נשלחות; האמיתיות: מוקדמת בסביבות 17:30-18:15, רגילה בסביבות 22:15-23:00 שעון ישראל).\n"
                f"ביומן: {len(j['trades'])} עסקאות. סיכום יומי אחרי סגירת המסחר, למידה שבועית בשישי.")
    state["last_scan"] = now
    save(STATE_FILE, state)
    save(JOURNAL, j)


if __name__ == "__main__":
    main()
    if not TEST:
        try:
            import listen
            listen.poll_once()   # עונה גם על הודעות שהגיעו בין סריקות
        except Exception as e:
            print("poll_once error:", e)
