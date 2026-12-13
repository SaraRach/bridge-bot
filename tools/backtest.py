# בדיקת סטופ ל"קנייה אחרי פאניקה": QQQ נפל >=2%, כניסה בפתיחה למחרת, החזקה 10 ימים, סטופים שונים לפי ATR.
import json, statistics, urllib.request, datetime as dt
UA = {"User-Agent": "Mozilla/5.0"}
def bars(t, rng="10y"):
    with urllib.request.urlopen(urllib.request.Request(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range={rng}&interval=1d", headers=UA), timeout=30) as r:
        d = json.loads(r.read().decode())
    r = d["chart"]["result"][0]; q = r["indicators"]["quote"][0]
    return [(ts, o, h, l, c) for ts, o, h, l, c in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"]) if None not in (o, h, l, c)]
def atr(b, i, n=14):
    tr = [max(b[k][2] - b[k][3], abs(b[k][2] - b[k-1][4]), abs(b[k][3] - b[k-1][4])) for k in range(i - n + 1, i + 1)]
    return sum(tr) / n
def sim(b, i, stop_m, hold=10):
    e = b[i + 1][1]; a = atr(b, i)
    stop = e - stop_m * a if stop_m else None
    for k in range(i + 1, i + 1 + hold):
        if stop and b[k][3] <= stop:
            return (min(stop, b[k][1]) / e - 1) * 100, True
    return (b[i + hold][4] / e - 1) * 100, False
for t in ["QQQ", "SPY"]:
    b = bars(t); n = len(b); h = n // 2
    thr = -2.0 if t == "QQQ" else -1.5
    idx = [i for i in range(15, n - 12) if (b[i][4] / b[i-1][4] - 1) * 100 <= thr]
    f = lambda i: dt.datetime.utcfromtimestamp(b[i][0]).strftime("%Y-%m")
    print(f"\n=== {t} ירידה {thr}% | {len(idx)} אירועים | {f(0)}–{f(n-1)} ===")
    for sm in (None, 1.5, 2.0, 2.5, 3.0, 4.0):
        res = [sim(b, i, sm) for i in idx]
        r = [x for x, _ in res]; hit = sum(s for _, s in res)
        h1 = [sim(b, i, sm)[0] for i in idx if i < h]; h2 = [sim(b, i, sm)[0] for i in idx if i >= h]
        print(f"סטופ {('אין' if sm is None else f'{sm}×ATR'):8s} | הצלחה {sum(x>0 for x in r)/len(r)*100:3.0f}% | ממוצע {statistics.mean(r):+.2f}% "
              f"| גרוע {min(r):+.1f}% | נעצר {hit:3d} | חצי1 {statistics.mean(h1):+.2f}% חצי2 {statistics.mean(h2):+.2f}%")
