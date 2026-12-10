# בדיקה: האם יש נתוני מחירים ממושב הלילה החדש (21:00-04:00 ET)?
import json, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
NY = ZoneInfo("America/New_York"); UA = {"User-Agent": "Mozilla/5.0"}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
        return json.loads(r.read().decode())
for t in ["NVDA", "TSLA", "AAPL", "SPY", "PLTR"]:
    for extra in ["&includePrePost=true", ""]:
        try:
            d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=5d&interval=15m{extra}")
            r = d["chart"]["result"][0]; q = r["indicators"]["quote"][0]
            night = [(datetime.fromtimestamp(ts, NY), v) for ts, v in zip(r["timestamp"], q["volume"])
                     if (datetime.fromtimestamp(ts, NY).hour >= 21 or datetime.fromtimestamp(ts, NY).hour < 4)]
            pre = [1 for ts in r["timestamp"] if 4 <= datetime.fromtimestamp(ts, NY).hour < 9]
            vol = sum(v or 0 for _, v in night)
            print(f"{t} prepost={'yes' if extra else 'no '} night_bars={len(night):3d} night_vol={vol:>12,} premarket_bars={len(pre)}",
                  "first_night:", night[0][0].strftime('%m-%d %H:%M') if night else "-")
        except Exception as e:
            print(t, extra, "error", e)
