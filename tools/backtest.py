# מעבדת בדיקה: מריץ שיטות על שנתיים של נתונים יומיים, לפני שהן שולחות התראה אמיתית.
import csv, io, json, statistics, sys, time, urllib.request
sys.path.insert(0, ".")
import chart

UA = {"User-Agent": "Mozilla/5.0"}


def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
        return json.loads(r.read().decode())


def bars(t):
    d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=2y&interval=1d")
    r = d["chart"]["result"][0]; q = r["indicators"]["quote"][0]
    out = []
    for ts, o, h, l, c, v in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"], q["volume"]):
        if None not in (o, h, l, c, v):
            out.append((ts // 86400, o, h, l, c, v))
    return out


def atr(b, i, n=14):
    trs = [max(b[k][2] - b[k][3], abs(b[k][2] - b[k - 1][4]), abs(b[k][3] - b[k - 1][4])) for k in range(i - n + 1, i + 1)]
    return sum(trs) / n


def trade(b, i, stop_mult=2.0, rr=3.0, days=10):
    """כניסה בפתיחה של יום i+1. סטופ/יעד/זמן. מחזיר תשואה באחוזים."""
    if i + 1 >= len(b):
        return None
    entry = b[i + 1][1]
    a = atr(b, i)
    stop = entry - stop_mult * a
    target = entry + rr * (entry - stop)
    for k in range(i + 1, min(i + 1 + days, len(b))):
        if b[k][3] <= stop:
            return (stop / entry - 1) * 100
        if b[k][2] >= target:
            return (target / entry - 1) * 100
    last = min(i + days, len(b) - 1)
    return (b[last][4] / entry - 1) * 100


def summarize(name, rets):
    if not rets:
        return f"{name}: אין עסקאות"
    wins = sum(r > 0 for r in rets)
    return (f"{name}: {len(rets)} עסקאות | הצלחה {wins / len(rets) * 100:.0f}% | ממוצע {statistics.mean(rets):+.2f}% "
            f"| חציון {statistics.median(rets):+.2f}% | סה\"כ {sum(rets):+.0f}%")


def main():
    uni = chart.load_universe()
    spy = bars("SPY")
    spy_ret = {spy[i][0]: (spy[i][4] / spy[i - 1][4] - 1) * 100 for i in range(1, len(spy))}
    stress_days = {d for d, r in spy_ret.items() if r <= -1.5}
    print(f"מניות: {len(uni)} | ימי לחץ (SPY ירד 1.5%+): {len(stress_days)}")
    res = {"storm": [], "storm_base": [], "breakout": [], "all_base": []}
    for n, t in enumerate(uni):
        try:
            b = bars(t)
        except Exception:
            continue
        time.sleep(0.05)
        cl = [x[4] for x in b]; vo = [x[5] for x in b]
        for i in range(210, len(b) - 1):
            d = b[i][0]
            day_ret = (cl[i] / cl[i - 1] - 1) * 100
            vol_ratio = vo[i] / (sum(vo[i - 20:i]) / 20)
            s50 = sum(cl[i - 49:i + 1]) / 50
            s200 = sum(cl[i - 199:i + 1]) / 200
            # בסיס להשוואה: כל יום רביעי, כל מניה (מדגם "סתם כניסה")
            if i % 5 == 0:
                r = trade(b, i); r is not None and res["all_base"].append(r)
            # 🌪️ שרדה את הסערה: השוק נפל 1.5%+, המניה עלתה 0.5%+ בנפח פי 1.5, ומעל ממוצע 50
            if d in stress_days:
                r = trade(b, i)
                if r is not None:
                    res["storm_base"].append(r)   # כל מניה ביום לחץ – להשוואה הוגנת
                    if day_ret >= 0.5 and vol_ratio >= 1.5 and cl[i] > s50:
                        res["storm"].append(r)
            # 📈 פריצה (קירוב יומי לשיטה הקיימת): מעל 50/200, תשואת 3 חודשים חיובית, שיא 20 יום, נפח פי 2, לא +6%
            if (cl[i] > s50 and cl[i] > s200 and cl[i] / cl[i - 63] > 1 and cl[i] > max(x[2] for x in b[i - 20:i])
                    and vol_ratio >= 2 and day_ret <= 6 and (b[i][2] - b[i][3]) / cl[i] >= 0.005):
                r = trade(b, i, stop_mult=1.5); r is not None and res["breakout"].append(r)
        if n % 100 == 0:
            print("...", n)
    print()
    print(summarize("🌪️ שרדה את הסערה", res["storm"]))
    print(summarize("   השוואה: כל המניות בימי לחץ", res["storm_base"]))
    print(summarize("📈 פריצה (השיטה הקיימת, קירוב)", res["breakout"]))
    print(summarize("   השוואה: כניסה אקראית", res["all_base"]))


if __name__ == "__main__":
    main()
