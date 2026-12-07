# שיטה גרפית: פריצה של מניה חזקה עם נפח מסחר חריג
import csv, io, time, urllib.request

USD = "$"

UNIVERSE = """AAPL MSFT NVDA AMZN GOOGL META TSLA AVGO ORCL AMD NFLX CRM ADBE INTC QCOM TXN MU
AMAT LRCX KLAC ASML TSM ARM SMCI DELL HPE ANET CSCO IBM NOW INTU PANW CRWD ZS NET DDOG SNOW
MDB PLTR SHOP UBER ABNB DASH COIN HOOD MSTR PYPL XYZ SOFI AFRM RBLX APP TTD ROKU SPOT
JPM BAC WFC GS MS C SCHW AXP V MA BRK-B
LLY NVO UNH JNJ PFE MRK ABBV AMGN GILD VRTX REGN ISRG MRNA
XOM CVX OXY COP SLB HAL
CAT DE GE BA LMT RTX NOC HON UPS FDX
WMT COST HD LOW TGT NKE SBUX MCD CMG LULU DIS
F GM RIVN LCID NIO
TEVA CHKP NICE WIX MNDY GLBE""".split()

MAX_PICKS = 3
SP500_URL = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
LAST_COUNT = 0


def load_universe():
    """הרשימה הקבועה + כל מניות S&P 500 (מתעדכן לבד)."""
    try:
        req = urllib.request.Request(SP500_URL, headers={"User-Agent": "Mozilla/5.0"})
        txt = urllib.request.urlopen(req, timeout=20).read().decode()
        sp = [r["Symbol"].strip().replace(".", "-") for r in csv.DictReader(io.StringIO(txt))]
    except Exception as e:
        print("universe error", e)
        sp = []
    return list(dict.fromkeys(UNIVERSE + sp))


def sma(xs, n):
    return sum(xs[-n:]) / n


def analyze(t, get, frac=1.0):
    d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1y&interval=1d")
    q = d["chart"]["result"][0]["indicators"]["quote"][0]
    rows = [(h, l, c, v) for h, l, c, v in zip(q["high"], q["low"], q["close"], q["volume"])
            if None not in (h, l, c, v)]
    if len(rows) < 210:
        return None
    hi = [r[0] for r in rows]; lo = [r[1] for r in rows]
    cl = [r[2] for r in rows]; vo = [r[3] for r in rows]
    c = cl[-1]
    s20, s50, s200 = sma(cl, 20), sma(cl, 50), sma(cl, 200)
    s50_before = sum(cl[-60:-10]) / 50
    trs = [max(hi[i] - lo[i], abs(hi[i] - cl[i - 1]), abs(lo[i] - cl[i - 1])) for i in range(len(cl) - 14, len(cl))]
    atr = sum(trs) / 14
    prior_high = max(hi[-21:-1])
    vol_ratio = (vo[-1] / frac) / (sum(vo[-21:-1]) / 20)
    ret63 = (c / cl[-64] - 1) * 100
    checks = {
        "מגמת עלייה": c > s50 > s200 and s50 > s50_before,
        "פריצה של שיא 20 יום": c > prior_high,
        "נפח מסחר חריג": vol_ratio >= (1.5 if frac >= 0.9 else 2.0),
        "לא רחוקה מדי מהממוצע": (c - s20) <= 3 * atr,
    }
    if not all(checks.values()):
        return None
    stop = c - 2 * atr
    risk = c - stop
    return {"t": t, "price": round(c, 2), "atr": atr, "stop": round(stop, 2),
            "target": round(c + 3 * risk, 2), "ret63": round(ret63, 1),
            "vol_ratio": round(vol_ratio, 1), "prior_high": round(prior_high, 2)}


def analyze_early(t, get, frac):
    """גרפית – פריצה מוקדמת (Technical Breakout), לפי המפרט המלא."""
    d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1y&interval=1d")
    q = d["chart"]["result"][0]["indicators"]["quote"][0]
    rows = [(h, l, c, v) for h, l, c, v in zip(q["high"], q["low"], q["close"], q["volume"])
            if None not in (h, l, c, v)]
    if len(rows) < 210:
        return None
    hi = [r[0] for r in rows]; lo = [r[1] for r in rows]
    cl = [r[2] for r in rows]; vo = [r[3] for r in rows]
    c, prev = cl[-1], cl[-2]
    s50, s200 = sma(cl, 50), sma(cl, 200)
    trs = [max(hi[i] - lo[i], abs(hi[i] - cl[i - 1]), abs(lo[i] - cl[i - 1])) for i in range(len(cl) - 14, len(cl))]
    atr = sum(trs) / 14
    high_20d = max(hi[-21:-1])
    vol_ratio = (vo[-1] / max(frac, 0.05)) / (sum(vo[-21:-1]) / 20)
    ret63 = (c / cl[-64] - 1) * 100
    day_gain = (c / prev - 1) * 100
    today_range = (hi[-1] - lo[-1]) / c * 100
    range_5d = sum((hi[i] - lo[i]) / cl[i] for i in range(-5, 0)) / 5 * 100
    checks = {
        "מגמת על": c > s50 and c > s200,
        "מומנטום 3 חודשים": ret63 > 0,
        "פריצת שיא 20 יום": c > high_20d,
        "נפח פי 2": vol_ratio >= 2.0,
        # מניה שנרכשה "ננעלת" סביב מחיר קבוע: כמעט בלי תנועה למרות נפח חריג
        "לא נעולה (M&A)": today_range >= 0.5 and range_5d >= 0.5 and atr / c * 100 >= 0.5,
        # לא לרדוף: לא אחרי קפיצה של 6% היום, ולא רחוק מנקודת הפריצה
        "לא מאוחר מדי": day_gain <= 6 and c <= high_20d * 1.015,
    }
    if not all(checks.values()):
        return None
    stop = min(min(lo[-5:]), c - 1.5 * atr)
    risk = c - stop
    if risk <= 0:
        return None
    return {"t": t, "price": round(c, 2), "atr": atr, "stop": round(stop, 2),
            "target": round(c + 3 * risk, 2), "ret63": round(ret63, 1),
            "vol_ratio": round(vol_ratio, 1), "prior_high": round(high_20d, 2)}


def scan(get, skip=(), frac=1.0, early=False):
    global LAST_COUNT
    found = []
    uni = load_universe()
    LAST_COUNT = len(uni)
    for t in uni:
        if t in skip:
            continue
        try:
            r = analyze_early(t, get, frac) if early else analyze(t, get, frac)
            if r:
                found.append(r)
        except Exception as e:
            print("chart error", t, e)
        time.sleep(0.1)
    found.sort(key=lambda r: -r["ret63"])
    return found[:MAX_PICKS]


def alert_text(r, capital, early=False):
    risk = r["price"] - r["stop"]
    lines = ["📈 שיטה: גרפית – פריצה מוקדמת" if early else "📈 שיטה: גרפית (פריצה)",
             f"🟢 לקנות: {r['t']}",
             f"כניסה: {'עכשיו' if early else 'לפני סגירת המסחר היום'}, עד {USD}{r['price'] * 1.005:.2f}",
             f"מחיר נוכחי: {USD}{r['price']:.2f}",
             f"סטופ: {USD}{r['stop']:.2f}",
             f"יעד: {USD}{r['target']:.2f} (פי 3 מהסיכון)"]
    if capital > 0:
        # 1% סיכון, אבל לעולם לא יותר מניות ממה שהתיק יכול לקנות
        qty = min(int(capital * 0.01 / risk), int(capital / (r["price"] * 1.005)))
        lines.append(f"כמות: {qty} מניות (סיכון 1% מהתיק)")
    lines += ["",
              "למה:",
              f"• פרצה את השיא של 20 הימים האחרונים ({USD}{r['prior_high']:.2f})",
              f"• נפח מסחר פי {r['vol_ratio']} מהרגיל" + (" (צפי ליום מלא)" if early else ""),
              f"• מגמת עלייה: מעל ממוצע 50 ו-200 יום",
              f"• עלתה {r['ret63']:+.0f}% בשלושת החודשים האחרונים",
              "",
              "יציאה: בסטופ, ביעד, או אחרי 10 ימי מסחר.",
              "🕒 לבצע במסחר הרגיל בלבד (16:30–23:00), סטופ פעיל רק בשעות הרגילות.",
              "⚠️ שיטה ניסיונית, לא ייעוץ השקעות."]
    return "\n".join(lines)
