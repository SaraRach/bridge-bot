# עוזר AI בטלגרם (Gemini, שכבה חינמית). עונה על שאלות עם ההקשר של הבוט.
import json, os, sys, urllib.request
import bot

KEY = os.environ.get("GEMINI_API_KEY", "").strip()
BASE = "https://generativelanguage.googleapis.com/v1beta"

RULES = """אתה האנליסט האישי של עוז בתוך בוט המסחר Bridge Signals. ענה תמיד בעברית, קצר וברור (מסך טלפון), בלי Markdown כבד.
השיטות של הבוט:
1. 🎲 פולימרקט (גשר ההסתברויות): כשהסתברות של אירוע בפולימרקט קופצת 15+ נקודות בשעה ומניה קשורה עוד לא זזה – נכנסים בכיוון. סטופ 2×ATR, יעד פי 2 מהסיכון, יציאה אחרי 3 ימי מסחר.
2. 📈 גרפית (פריצה), לקראת סגירה: מגמת עלייה מעל ממוצע 50 ו-200, פריצת שיא 20 יום, נפח פי 1.5. סטופ 2×ATR, יעד פי 3 מהסיכון, עד 10 ימי מסחר.
3. 📈 גרפית מוקדמת, שעה אחרי הפתיחה: מעל SMA50 ו-SMA200, תשואה חיובית ב-3 חודשים, פריצת שיא 20 יום, צפי נפח פי 2. מסננים: מניה "נעולה" (מיזוג, טווח יומי <0.5%) ורדיפה (עלתה >6% היום או >1.5% מעל הפריצה). סטופ = הנמוך מבין שפל 5 ימים ל-1.5×ATR, יעד פי 3, עד 10 ימי מסחר.
סיכון 1% מתיק של $10,000 לעסקה. ביצוע במסחר הרגיל בלבד (16:30–23:00 שעון ישראל).
כללים: אל תמציא מחירים או חדשות שאין לך – אמור שאין לך את המידע. הבחן בין עובדה לבין הערכה. אינך יועץ השקעות; ההחלטה של עוז. אינך יכול לשנות את הבוט – לשינויים יש לפנות ל-Claude בצ'אט."""


def call(path, body=None):
    url = f"{BASE}/{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"x-goog-api-key": KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def pick_model(state):
    """בוחר את מודל ה-Flash החדש ביותר שזמין למפתח (בלי לנחש שמות)."""
    if state.get("ai_model"):
        return state["ai_model"]
    models = call("models?pageSize=200").get("models", [])
    ok = [m["name"] for m in models if "generateContent" in m.get("supportedGenerationMethods", [])
          and "flash" in m["name"] and not any(x in m["name"] for x in ("lite", "image", "tts", "audio", "live", "exp", "thinking"))]
    if not ok:
        ok = [m["name"] for m in models if "generateContent" in m.get("supportedGenerationMethods", [])]
    def ver(n):
        import re
        v = re.findall(r"(\d+(?:\.\d+)?)", n)
        return (float(v[0]) if v else 0, "preview" not in n, -len(n))
    ok.sort(key=ver, reverse=True)
    state["ai_model"] = ok[0]
    return ok[0]


def context(j):
    trades = j["trades"]
    n, w, r, a = bot.stats(trades)
    lines = [f"סטטיסטיקה: {n} עסקאות נסגרו, {w} הצליחו ({r:.0f}%), ממוצע {a:+.1f}%."]
    for meth, name in bot.METHODS.items():
        mn, mw, mr, ma = bot.stats([t for t in trades if t.get("method", "poly") == meth])
        lines.append(f"{name}: {mn} נסגרו, {mr:.0f}% הצלחה, ממוצע {ma:+.1f}%")
    lines.append("מושתקות: " + (", ".join(j["muted"]) or "אין"))
    lines.append("עסקאות (אחרונות קודם):")
    for t in list(reversed(trades))[:40]:
        lines.append(json.dumps({k: t.get(k) for k in ("date", "t", "method", "dir", "entry", "stop", "target",
                                                      "status", "exit", "pct", "now_pct", "closed", "q")}, ensure_ascii=False))
    return "\n".join(lines)


def answer(question, j, state, prices=None):
    if not KEY:
        return None
    model = pick_model(state)
    hist = state.get("ai_history", [])[-8:]
    contents = [{"role": h["role"], "parts": [{"text": h["text"]}]} for h in hist]
    extra = f"\nמחירים עכשיו: {json.dumps(prices, ensure_ascii=False)}" if prices else ""
    contents.append({"role": "user", "parts": [{"text": question}]})
    body = {"systemInstruction": {"parts": [{"text": RULES + "\n\nנתוני הבוט:\n" + context(j) + extra}]},
            "contents": contents,
            "generationConfig": {"maxOutputTokens": 1200, "temperature": 0.4}}
    res = call(f"{model}:generateContent", body)
    text = "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"]).strip()
    hist += [{"role": "user", "text": question}, {"role": "model", "text": text}]
    state["ai_history"] = hist[-8:]
    return text[:3900] or "לא התקבלה תשובה."


if __name__ == "__main__":
    # בדיקה: שולח שאלה לדוגמה ומעביר את התשובה לטלגרם
    j = bot.load(bot.JOURNAL, {})
    j.setdefault("trades", []); j.setdefault("muted", [])
    st = {}
    import time
    if KEY and "--models" in sys.argv:
        ms = call("models?pageSize=200").get("models", [])
        print("MODELS:", [m["name"].split("/")[-1] for m in ms if "generateContent" in m.get("supportedGenerationMethods", [])])
        print("PICK:", pick_model({}))
        sys.argv.remove("--models")
    t0 = time.time()
    try:
        a = answer(sys.argv[1] if len(sys.argv) > 1 else "תציג את עצמך במשפט, ותסכם במשפט אחד את מצב העסקאות.", j, st)
        msg = f"🤖 בדיקת AI ({st.get('ai_model', '?').split('/')[-1]}):\n\n{a}" if a else "🤖 אין מפתח GEMINI_API_KEY."
    except Exception as e:
        msg = f"🤖 בדיקת AI נכשלה: {type(e).__name__}: {str(e)[:200]}"
    print(msg, f"[{time.time() - t0:.1f}s]")
    bot.send(j, msg)
