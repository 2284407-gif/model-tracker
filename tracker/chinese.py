"""Chinese version of an alert for the owner's private chat. Groups get the English one.

Gemini writes it. Without a key, or when no model answers, the private chat gets the
fixed parts in Chinese and the rest in English: an alert never waits for its translation.
"""
import json
import os
import re
import urllib.request

_PROMPT = """Translate this alert about AI models and products into Simplified Chinese for a reader
who does not read English. Plain, short, everyday words. Do not add anything that is not there.
Keep model names, product names, names of shows and channels ("Release Notes"), people's names, IDs,
code strings, prices and numbers exactly as written.

Title: {title}
Items (number | name | detail):
{items}

Reply with JSON only:
{{"title": "the title in Chinese",
  "items": ["for each item, in order, one line in Chinese saying what it is: the detail translated.
   Do not repeat the number or the name; only if the name is an English sentence or a video title,
   start with its translation"]}}"""

_MODELS = ("gemini-flash-lite-latest", "gemini-flash-latest", "gemini-2.5-flash")


def _clean(line, name):
    """Drop a repeated '1 | name | ' at the start."""
    line = re.sub(r"^\d+\s*\|\s*", "", line)
    if line.startswith(name):
        line = line[len(name):].lstrip(" |:：·-") or line
    return line.replace(" | ", " · ")


def translate(alert):
    """{"title": str, "items": [str, ...]} or None."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key or not alert["items"]:
        return None
    items = "\n".join("%d | %s | %s" % (n, i["name"], i.get("detail", ""))
                      for n, i in enumerate(alert["items"], 1))
    body = json.dumps({
        "contents": [{"parts": [{"text": _PROMPT.format(title=alert["headline"], items=items)}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}).encode()
    for model in _MODELS:
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
            data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                res = json.loads(r.read())
            out = json.loads(res["candidates"][0]["content"]["parts"][0]["text"])
            title, lines = str(out["title"]).strip(), [str(x).strip() for x in out["items"]]
            lines = [_clean(x, i["name"]) for x, i in zip(lines, alert["items"])] if \
                len(lines) == len(alert["items"]) else lines
            if len(lines) == len(alert["items"]) and re.search(r"[\u4e00-\u9fff]", title + "".join(lines)):
                return {"title": title[:120], "items": [x[:220] for x in lines]}
            print("  ! translation with %s: wrong shape" % model)
        except Exception as e:
            print("  ! translation with %s failed: %s" % (model, str(e)[:80]))
    return None
