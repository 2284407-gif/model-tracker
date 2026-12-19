"""Last check before a message goes out: Gemini, with Google Search, decides if
the alert is worth a post on an AI-leaks account.

post  -> sent, marked 🔥 with a one-line reason in Chinese
look  -> sent, marked 👀
skip  -> not sent (printed in the run log)

Needs GEMINI_API_KEY. Without it, or if the call fails, every alert is sent as before.
"""
import json
import os
import re
import urllib.request

_PROMPT = """You screen alerts for an X account that posts AI model leaks and launches
(cards like "New model ID spotted in code", "New Arena checkpoint", "New price list").
Today is {today}. Use Google Search to check whether the thing is already public, and since when.

Alert source: {source}
Alert title: {title}
Items:
{items}

Decide:
- "post": worth a post. An unreleased or just-surfaced model name or codename from a real lab,
  a stealth/anonymous model, a new Arena checkpoint, a price list or feature for something not
  announced yet, a real launch from a lab today.
- "look": might matter but is weak or unclear.
- "skip": junk. Community fine-tunes, merges or quantizations; a model released weeks ago
  showing up in one more app or catalogue; a renamed or speed variant of a known model;
  bug-fix, performance or test pull requests; developer, error or CSS strings; placeholders,
  random strings, docs pages.

Reply with JSON only:
{{"verdict": "post|look|skip", "reason": "one short sentence in Simplified Chinese, at most 30 characters, saying what it is and why"}}"""


def judge(alert, today):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    items = "\n".join("- %s | %s" % (i.get("name", ""), i.get("detail", ""))
                      for i in alert["items"][:12])
    if alert.get("subline"):
        items = alert["subline"] + "\n" + items
    prompt = _PROMPT.format(today=today, source=alert["source"], title=alert["headline"], items=items)
    tries = [(m, search) for search in (True, False)
             for m in ("gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest")]
    for model, search in tries:
        cfg = {"contents": [{"parts": [{"text": prompt if search else prompt.replace(
            "Use Google Search to check", "From what you know, judge")}]}],
               "generationConfig": {"temperature": 0.1}}
        if search:
            cfg["tools"] = [{"google_search": {}}]
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
            data=json.dumps(cfg).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                res = json.loads(r.read())
            text = "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"])
            m = re.search(r"\{.*\}", text, re.S)
            out = json.loads(m.group(0))
            verdict = str(out.get("verdict", "")).lower()
            if verdict in ("post", "look", "skip"):
                return verdict, str(out.get("reason", ""))[:80]
        except Exception as e:
            why = ""
            if hasattr(e, "read"):
                try:
                    why = json.loads(e.read()).get("error", {}).get("message", "")
                except Exception:
                    pass
            print("  ! judge with %s%s failed: %s %s" % (model, " + search" if search else "",
                                                       str(e)[:60], why[:160]))
    return None
