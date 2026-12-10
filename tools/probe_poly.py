# בדיקה חד-פעמית: אילו שווקים בפולימרקט עוסקים במחיר של מניה ספציפית?
import json, re, urllib.request
UA = {"User-Agent": "Mozilla/5.0"}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
        return json.loads(r.read().decode())
rows = []
for off in range(0, 2000, 100):
    b = get(f"https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=100&offset={off}")
    if not b: break
    rows += b
pat = re.compile(r"\b(close|finish|end|above|below|reach|hit)\b.*\$\s?\d", re.I)
stock = [m for m in rows if pat.search(m.get("question","")) and not re.search(r"bitcoin|btc|ethereum|eth|solana|xrp|crypto|gold|oil|silver", m.get("question",""), re.I)]
print("total active markets scanned:", len(rows))
print("stock-price-like markets:", len(stock))
for m in sorted(stock, key=lambda m: -float(m.get("volumeNum") or 0))[:40]:
    print(f"{float(m.get('volumeNum') or 0):>12,.0f}$ | {m.get('endDate','')[:10]} | {m['question'][:110]}")
