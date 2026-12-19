"""Ask a lab's own API about model names that are not public yet.

With your own API key, each run sends a one-token request for a few likely
next names (kimi-k3.2-flash, kimi-k4, ...) that are not in the public model
list. A name the API does not know answers like a made-up name. A name that
answers differently (no permission, not available yet, or it actually works)
is reported once: that usually means the model is being set up for launch.

Only official endpoints and your own keys are used.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

from ..util import UA

NAME = "api_probe"
PER_RUN = 8          # requests per provider per run (free tiers allow few per minute)
SUFFIXES = ["", "-flash", "-turbo", "-thinking", "-preview", "-pro", "-max", "-mini",
            "-thinking-preview", "-turbo-preview", "-instruct", "-base"]

# provider, key env var, API bases (first that accepts the key wins), regex of the
# family's versioned IDs, name template
PROBES = [
    ("Moonshot", "MOONSHOT_API_KEY", ["https://api.moonshot.ai/v1", "https://api.moonshot.cn/v1"],
     r"^kimi-k(\d+)(?:\.(\d+))?", "kimi-k{v}"),
]


def _call(base, key, path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": "Bearer " + key, "User-Agent": UA,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def _signature(status, data, name):
    """What kind of answer this is, with the model name and request IDs taken out."""
    if status == 200:
        return "live"
    err = data.get("error") if isinstance(data, dict) else None
    err = err if isinstance(err, dict) else {}
    msg = str(err.get("message") or err.get("code") or data)[:200]
    msg = msg.replace(name, "<model>")
    msg = re.sub(r"[0-9a-f]{8,}|\d{4,}", "#", msg)
    return "%d %s %s" % (status, err.get("type") or err.get("code") or "", msg.strip())


def candidates(known, rx, template):
    vers = []
    for mid in known:
        m = re.match(rx, mid)
        if m:
            vers.append((int(m.group(1)), int(m.group(2) or 0)))
    if not vers:
        return []
    major, minor = max(vers)
    nexts = ["%d.%d" % (major, minor + 1), "%d.%d" % (major, minor + 2), "%d" % (major + 1),
             "%d.0" % (major + 1), "%d.1" % (major + 1)]
    out = [template.format(v=v) + suf for v in nexts for suf in SUFFIXES]
    return [c for c in out if c not in known]


def collect(prev):
    prev = prev or {}
    cur = {}
    for provider, env, bases, rx, template in PROBES:
        key = os.environ.get(env)
        if not key:
            continue
        base, known = None, None
        for b in bases:
            status, data = _call(b, key, "/models")
            if status == 200:
                base, known = b, {m.get("id", "") for m in data.get("data", [])}
                break
        if not base:
            print("  %s: key not accepted (%s)" % (provider, status))
            continue
        names = candidates(known, rx, template)
        if not names:
            continue
        # what the API says about a name that cannot exist
        fake = template.format(v="0.0") + "-zz-tracker-check"
        status, data = _call(base, key, "/chat/completions", {
            "model": fake, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1})
        if status == 429:
            print("  %s: refused for now (%s), next run" % (provider, _signature(status, data, fake)[:200]))
            continue
        missing = _signature(status, data, fake)
        ckey = "_cursor:" + provider
        start = int((prev.get(ckey) or {}).get("id") or 0) % len(names)
        print("  %s: %d known, %d candidate names, checking from #%d; unknown name answers: %s"
              % (provider, len(known), len(names), start, missing[:120]))
        n = 0
        for i in range(PER_RUN):
            name = names[(start + i) % len(names)]
            time.sleep(1)
            status, data = _call(base, key, "/chat/completions", {
                "model": name, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1})
            if status == 429:
                break
            n += 1
            sig = _signature(status, data, name)
            odd = sig != missing
            if odd:
                print("   ! %s -> %s" % (name, sig[:160]))
            kind = "live" if sig == "live" else "answers differently" if odd else "unknown"
            cur["%s:%s:%s" % (provider, name, sig if odd else "missing")] = {
                "id": "probe:%s:%s" % (provider.lower(), name), "name": name,
                "detail": "%s API · %s · %s" % (provider, kind, sig[:120]) if odd else "",
                "url": "", "group": provider, "silent": not odd, "always": True,
                "org": provider + " " + name,
                "title": "%s API knows an unreleased model name" % provider}
        cur[ckey] = {"id": str(start + n), "silent": True, "group": provider}
    return cur
