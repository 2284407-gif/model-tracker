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
Company (from the model name or the account that published it): {company}
Alert title: {title}
Items:
{items}

Check the "skip" list first: if any of it applies, answer "skip" even when the name is new to you.
Your training may not know recent models, so not recognising a name only counts for a new base
model name, never for a speed/size variant of a known family or a code change.

Decide:
- "post": worth a post. An unreleased or just-surfaced model name or codename from a real lab,
  a stealth/anonymous model, a new Arena checkpoint, a price list or feature for something not
  announced yet, a real launch from a lab today. "Open weights" alerts: a lab putting out the
  weights of its own main model for the first time, even if the model was already in an API.
- "look": might matter but is weak or unclear.
  A model you do not recognise from a known lab (OpenAI, Google, Anthropic, Meta, xAI, DeepSeek,
  Qwen, Moonshot, Zhipu, MiniMax, Mistral and so on) on OpenRouter, an official API or an Arena
  is "post": new names are the whole point of this account.
- "skip": junk. IDs with a random-looking short suffix (o7-2z, gpt-5-x9); a bare family plus
  generation number for a generation that already exists (gemini-2, gpt-4) which is usually a
  placeholder in code. Community fine-tunes, merges or quantizations; a model released weeks ago
  showing up in one more app or catalogue; a renamed or speed variant of a known model (-highspeed, -fast, -lightning, -turbo of an existing
  version);
  pull requests that add kernels, hardware support, routes, fixes, speed-ups or tests for a model
  (the model name in them is usually already out); developer, error or CSS strings; placeholders,
  random strings, docs pages.

Alerts titled "New <app> features" or "New text in <app>" are about product features, not models;
the rules above about models do not apply to them. Decide only this: does it show a new thing a user
of that product could do, or a new product or plan name?
- "post": yes, it is notable and from a well-known AI product (examples: bots you can message and team
  bots in Antigravity, voice mode in Claude Code, "Grok Bot is included in your plan").
- "look": yes, but small, or it is unclear what it is.
- "skip": error messages, labels, permission or display settings, small tweaks, internal plumbing.

Reply with JSON only:
{{"verdict": "post|look|skip", "reason": "one short sentence in Simplified Chinese, at most 30 characters, saying what it is and why"}}"""


_SEARCH = [True]  # turned off for the run once the search quota is used up


def judge(alert, today):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    items = "\n".join("- %s | %s" % (i.get("name", ""), i.get("detail", ""))
                      for i in alert["items"][:12])
    if alert.get("subline"):
        items = alert["subline"] + "\n" + items
    prompt = _PROMPT.format(today=today, source=alert["source"], title=alert["headline"], items=items,
                            company=alert.get("company", "unknown"))
    tries = [(m, search) for search in ((True, False) if _SEARCH[0] else (False,))
             for m in ("gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest")]
    for model, search in tries:
        if search and not _SEARCH[0]:
            continue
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
            if search and "quota" in why.lower():
                _SEARCH[0] = False
            print("  ! judge with %s%s failed: %s %s" % (model, " + search" if search else "",
                                                       str(e)[:60], why[:160]))
    return None
