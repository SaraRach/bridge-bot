# מקשיב לטלגרם בזמן ההמתנה בין סריקות, ועונה לפקודות. עונה רק לבעלים.
import json, os, sys, time, urllib.request, urllib.parse
from datetime import datetime, date
import bot
import ai

STATE = bot.STATE_FILE
HELP = ("פקודות:\n"
        "/status – עסקאות פתוחות ומצבן עכשיו (או: מצב)\n"
        "/stats – אחוז הצלחה לכל שיטה (או: סטטיסטיקה)\n"
        "/test – האם הבוט חי (או: טסט)\n"
        "/help – הרשימה הזו (או: עזרה)\n"
        "כל הודעה אחרת = שאלה ל-AI.")


def tg(method, params=None, timeout=20):
    url = f"https://api.telegram.org/bot{bot.TOKEN}/{method}"
    data = urllib.parse.urlencode(params or {}).encode()
    req = urllib.request.Request(url, data=data, headers=bot.UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def price_now(t):
    d = bot.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1d&interval=5m")
    c = [x for x in d["chart"]["result"][0]["indicators"]["quote"][0]["close"] if x]
    return c[-1]


def trading_days_since(day):
    d0 = date.fromisoformat(day)
    n, d = 0, d0
    while d < date.today():
        d = date.fromordinal(d.toordinal() + 1)
        if d.weekday() < 5:
            n += 1
    return n


def status_text(j):
    opens = [t for t in j["trades"] if t["status"] == "open"]
    if not opens:
        return "אין כרגע עסקאות פתוחות."
    lines = [f"📂 עסקאות פתוחות: {len(opens)}", ""]
    for t in opens:
        up = t["dir"] == "up"
        try:
            p = price_now(t["t"])
            pct = (p - t["entry"]) / t["entry"] * 100 * (1 if up else -1)
            now = f"עכשיו {bot.USD}{p:.2f} ({pct:+.1f}%)"
        except Exception:
            now = "מחיר עכשיו: לא זמין"
        lines += [f"{bot.METHODS.get(t.get('method', 'poly'), '')} {t['t']} ({'קנייה' if up else 'שורט'})",
                  f"  כניסה {bot.USD}{t['entry']:.2f} | {now}",
                  f"  סטופ {bot.USD}{t['stop']:.2f} | יעד {bot.USD}{t['target']:.2f}",
                  f"  יום {trading_days_since(t['date'])} מתוך {t.get('days', 3)}", ""]
    return "\n".join(lines).strip()


def stats_text(j):
    trades = j["trades"]
    n, w, r, a = bot.stats(trades)
    opens = sum(t["status"] == "open" for t in trades)
    if not n:
        return f"עוד אין עסקאות שנסגרו (פתוחות: {opens}), אז אין עדיין אחוז הצלחה."
    lines = [f"🎯 סה\"כ: {r:.0f}% הצלחה ({w}/{n}), ממוצע {a:+.1f}% לעסקה", f"פתוחות: {opens}", ""]
    for meth, name in bot.METHODS.items():
        mn, mw, mr, ma = bot.stats([t for t in trades if t.get("method", "poly") == meth])
        lines.append(f"{name}: " + (f"{mr:.0f}% ({mw}/{mn}), ממוצע {ma:+.1f}%" if mn else "אין עדיין עסקאות שנסגרו"))
    if j["muted"]:
        lines += ["", "מושתקות: " + ", ".join(j["muted"])]
    return "\n".join(lines)


def test_text(state):
    last = state.get("last_scan")
    when = datetime.fromtimestamp(last, bot.NY).astimezone(bot.ZoneInfo("Asia/Jerusalem")).strftime("%H:%M") if last else "לא ידוע"
    return f"✅ הבוט חי ומקשיב.\nסריקה אחרונה: {when} (שעון ישראל)."


def reply(text, j, state):
    t = text.strip().lower().lstrip("/").split("@")[0]
    if t in ("status", "מצב"):
        return status_text(j)
    if t in ("stats", "סטטיסטיקה"):
        return stats_text(j)
    if t in ("test", "טסט"):
        return test_text(state)
    if t in ("help", "עזרה", "start"):
        return HELP
    if ai.KEY:
        try:
            tg("sendChatAction", {"chat_id": j.get("chat"), "action": "typing"})
        except Exception:
            pass
        try:
            prices = {}
            for t in {x["t"] for x in j["trades"] if x["status"] == "open"}:
                try:
                    prices[t] = round(price_now(t), 2)
                except Exception:
                    pass
            return ai.answer(text, j, state, prices)
        except Exception as e:
            print("ai error:", type(e).__name__, str(e)[:200])
            state.pop("ai_model", None)   # בפעם הבאה יבחר מודל מחדש
            return "🤖 ה-AI לא זמין כרגע (אולי עברנו את המכסה החינמית לדקה). נסה שוב עוד רגע.\n\n" + HELP
    return "קיבלתי. שאלות חופשיות יעבדו אחרי שיחובר מפתח AI.\nבינתיים אפשר:\n\n" + HELP


def main(seconds):
    deadline = time.time() + seconds
    j = bot.load(bot.JOURNAL, {})
    owner = str(os.environ.get("TELEGRAM_CHAT_ID", "") or j.get("chat") or "")
    if not bot.TOKEN or not owner:
        time.sleep(max(0, deadline - time.time()))
        return
    state = bot.load(STATE, {"hist": {}, "sent": {}})
    if not state.get("commands_set"):
        try:
            tg("setMyCommands", {"commands": json.dumps([
                {"command": "status", "description": "עסקאות פתוחות ומצבן"},
                {"command": "stats", "description": "אחוז הצלחה לכל שיטה"},
                {"command": "test", "description": "האם הבוט חי"},
                {"command": "help", "description": "רשימת פקודות"}])})
            state["commands_set"] = True
        except Exception as e:
            print("setMyCommands error:", e)
    offset = state.get("tg_offset", 0)
    while time.time() < deadline - 5:
        wait = int(min(50, deadline - time.time() - 5))
        if wait < 1:
            break
        try:
            res = tg("getUpdates", {"offset": offset, "timeout": wait}, timeout=wait + 15)["result"]
        except Exception as e:
            print("listen error:", e)
            time.sleep(min(3, max(0, deadline - time.time())))   # ניתוק רגעי מטלגרם: מנסים שוב מהר
            continue
        for u in res:
            offset = u["update_id"] + 1
            m = u.get("message") or {}
            text = m.get("text")
            if not text or str(m.get("chat", {}).get("id")) != owner:
                continue  # עונה רק לבעלים
            j = bot.load(bot.JOURNAL, j)
            try:
                bot.send(j, reply(text, j, state))
            except Exception as e:
                print("reply error:", e)
        keep = {k: state.get(k) for k in ("commands_set", "ai_model", "ai_history") if state.get(k) is not None}
        state = {**bot.load(STATE, state), **keep, "tg_offset": offset}
        bot.save(STATE, state)
    rest = deadline - time.time()
    if rest > 0:
        time.sleep(rest)


def poll_once():
    """בודק פעם אחת הודעות שממתינות (בלי להמתין) ועונה עליהן."""
    j = bot.load(bot.JOURNAL, {})
    j.setdefault("trades", []); j.setdefault("muted", [])
    owner = str(os.environ.get("TELEGRAM_CHAT_ID", "") or j.get("chat") or "")
    if not bot.TOKEN or not owner:
        return
    state = bot.load(STATE, {"hist": {}, "sent": {}})
    offset = state.get("tg_offset", 0)
    try:
        res = tg("getUpdates", {"offset": offset, "timeout": 0})["result"]
    except Exception as e:
        print("poll error:", e)
        return
    for u in res:
        offset = u["update_id"] + 1
        m = u.get("message") or {}
        text = m.get("text")
        if not text or str(m.get("chat", {}).get("id")) != owner:
            continue
        try:
            bot.send(j, reply(text, j, state))
        except Exception as e:
            print("reply error:", e)
    keep = {k: state.get(k) for k in ("commands_set", "ai_model", "ai_history") if state.get(k) is not None}
    bot.save(STATE, {**bot.load(STATE, state), **keep, "tg_offset": offset})


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 600)
