# בדיקת יציבות: "קנייה אחרי יום פאניקה" על מדדים, לפי ספים, תקופות החזקה, ושתי חצאי התקופה.
import json, statistics, urllib.request
UA = {"User-Agent": "Mozilla/5.0"}
def bars(t, rng="10y"):
    with urllib.request.urlopen(urllib.request.Request(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range={rng}&interval=1d", headers=UA), timeout=30) as r:
        d = json.loads(r.read().decode())
    r = d["chart"]["result"][0]; q = r["indicators"]["quote"][0]
    return [(ts, o, h, l, c) for ts, o, h, l, c in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"]) if None not in (o, h, l, c)]
def run(b, thr, hold, start, end):
    ev, base = [], []
    for i in range(max(1, start), min(end, len(b) - hold - 1)):
        r = (b[i][4] / b[i - 1][4] - 1) * 100
        ret = (b[i + hold][4] / b[i + 1][1] - 1) * 100   # כניסה בפתיחה למחרת, יציאה בסגירה אחרי hold ימים
        base.append(ret)
        if r <= thr:
            ev.append(ret)
    return ev, base
def line(ev, base):
    if not ev: return "אין אירועים"
    return (f"{len(ev):3d} אירועים | הצלחה {sum(x > 0 for x in ev) / len(ev) * 100:3.0f}% | ממוצע {statistics.mean(ev):+.2f}% "
            f"| רגיל {statistics.mean(base):+.2f}% | יתרון {statistics.mean(ev) - statistics.mean(base):+.2f}%")
for t in ["SPY", "QQQ"]:
    b = bars(t)
    n = len(b); h = n // 2
    import datetime as dt
    f = lambda i: dt.datetime.utcfromtimestamp(b[i][0]).strftime("%Y-%m")
    print(f"\n=== {t} | {f(0)} עד {f(n-1)} ({n} ימים) ===")
    for thr in (-1.5, -2.0, -3.0):
        for hold in (5, 10):
            print(f"ירידה {thr}% , החזקה {hold:2d} | הכול: {line(*run(b, thr, hold, 1, n))}")
            print(f"{'':24s}| חצי 1 ({f(0)}–{f(h)}): {line(*run(b, thr, hold, 1, h))}")
            print(f"{'':24s}| חצי 2 ({f(h)}–{f(n-1)}): {line(*run(b, thr, hold, h, n))}")
