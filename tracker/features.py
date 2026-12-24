"""Feature changes between two versions of an app.

Each scanned app version leaves a list of "feature strings": quoted setting
keys (jetski.dictation.native_audio), component and command names
(computer-live-window-tab-dismiss) and flag names (enable_native_audio). The
strings that are in the new version but not the old one are the changes.

With GEMINI_API_KEY set, Gemini turns that list into a few readable bullets
(feature name, the key, what it seems to do). Without it, the most telling
strings are sent as they are.
"""
import json
import os
import re
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, "state", "features")

_DOTTED = re.compile(rb"""["'`]([a-z][A-Za-z0-9_]{1,30}(?:\.[a-z][A-Za-z0-9_]{1,40}){1,5})["'`]""")
_KEBAB = re.compile(rb"""["'`]([a-z]{2,15}(?:-[a-z]{2,15}){2,7})["'`]""")
_SNAKE = re.compile(rb"""["'`]([a-z]{2,15}(?:_[a-z0-9]{2,15}){2,7})["'`]""")
# interface text and tool descriptions: 3 to 12 words, starting with a capital letter
_SENTENCE = re.compile(rb"""["'`]([A-Z][a-z'\xe2\x80\x99]+(?: [A-Za-z][A-Za-z'-]*){2,11}[.!?]?)["'`]""")
_NOT_SENTENCE = re.compile(
    r"(?i)\b(failed|cannot|can't|could not|couldn't|unable|invalid|unexpected|unknown|missing|must|"
    r"expected|error|undefined|deprecated|unsupported|not supported|copyright|license|"
    r"lorem|javascript|webpack|css)\b")
# field names in a compiled Go program (`json:"singleUserBotDm"`)
_GO_JSON = re.compile(rb'json:"([a-z][A-Za-z0-9_]{7,60})')
# types in Google's Go programs (Antigravity): jetski/cli/model/model.(*BotsModel).Open
_GO_TYPE = re.compile(rb"google3/third_party/jetski/(?:[a-z0-9_]+/)*([a-z0-9_]+)\.(?:\(\*)?([A-Za-z][A-Za-z0-9_]{4,60})")
# file names, domains, module paths and other strings that are not features
_NOT_FEATURE = re.compile(
    r"\.(js|mjs|cjs|ts|tsx|json|css|scss|html|md|png|svg|jpg|gif|woff2?|ttf|wasm|node|map|txt|"
    r"ya?ml|py|sh|exe|dll|so|dylib|zip|gz)$|^(www|http|https|com|org|net|io|node|npm|vs|"
    r"vscode-|monaco|webpack|babel|react|lodash|core-js|aws|azure)\b|\.(com|org|net|io|dev|ai|"
    r"google|microsoft)\b|^(application|text|image|audio|video|font)\.|^(text|application)-|"
    r"-(webkit|moz|ms)-|^(webkit|moz|ms)-|^(aria|data)-|^(sans|serif|mono)-|(^|_)(x|y|z|i|n)_\d")
_PREFIXES = ("jetski", "antigravity", "cascade", "windsurf", "cursor", "codex", "claude", "chatgpt",
             "copilot", "gemini", "agent", "computer", "voice", "dictation", "browser", "memory",
             "tengu", "kiro", "cline", "kilo", "trae", "lingma", "qwen", "codebuddy", "q.")


def extract(data, out):
    """Add the feature strings found in a chunk of bundled JavaScript (bytes) to `out`."""
    for rx in (_DOTTED, _KEBAB, _SNAKE):
        for m in rx.finditer(data):
            s = m.group(1).decode("ascii", "ignore")
            if 8 <= len(s) <= 90 and not _NOT_FEATURE.search(s):
                out.add(s)
    for m in _SENTENCE.finditer(data):
        s = m.group(1).decode("utf-8", "ignore")
        if 12 <= len(s) <= 90 and not _NOT_SENTENCE.search(s):
            out.add(s)


def in_old_rules(s):
    """True if FEATURES_VERSION 2 already collected this kind of string."""
    return any(rx.fullmatch(b'"' + s.encode() + b'"') for rx in (_DOTTED, _KEBAB, _SNAKE))


def extract_binary(data, out):
    """Same for a chunk of a compiled program: Go field names and Go type names are readable."""
    for m in _GO_JSON.finditer(data):
        out.add(m.group(1).decode("ascii"))
    for m in _GO_TYPE.finditer(data):
        if not m.group(1).endswith(b"_go_proto"):
            out.add("%s.%s" % (m.group(1).decode("ascii"), m.group(2).decode("ascii")))


def load(key):
    p = os.path.join(STORE, re.sub(r"[^A-Za-z0-9_.-]", "_", key) + ".txt")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return set(f.read().split("\n")) - {""}


def save(key, feats):
    os.makedirs(STORE, exist_ok=True)
    p = os.path.join(STORE, re.sub(r"[^A-Za-z0-9_.-]", "_", key) + ".txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(feats)) + "\n")


def _score(s):
    low = s.lower()
    sc = 0
    if low.startswith(_PREFIXES) or any(("." + p) in low or ("-" + p) in low for p in _PREFIXES[:8]):
        sc += 5
    if "." in s:
        sc += 3
    if " " in s:
        sc += 3
    sc += 2 * bool(re.search(r"(?<![a-z])bots?(?![a-z])|Bots?(?![a-z])|[Tt]eam|[Vv]oice|[Mm]emory|[Ss]warm", s))
    if s.startswith(("commands.", "model.")):  # Go: a command or a screen, not plumbing
        sc += 3
    sc += min(s.count("-") + s.count("_") + s.count("."), 4)
    return sc


def rank(strings):
    return sorted(strings, key=lambda s: (-_score(s), s))


RAW = "new in this version's code"  # detail of a string no AI model has explained

_PROMPT = """You read a diff of strings from the bundled code of {app}, version {old} -> {new}.
These quoted strings are new in this version: setting keys, component names, command IDs, flags,
interface text, and Go type names (model.BotsModel).
Most are noise (library internals, CSS, telemetry plumbing, error handling). Pick at most 6 that
point to something new a user can see or do, or to a model. The strongest sign is one new word that
turns up in many strings (botsCommand, BotsModel, BotDecisionModel -> bots you can message, with
decisions to answer). Group strings that belong to one feature, the biggest feature first. Leave
out small settings, labels and error messages.

Return JSON: a list of objects with
  "feature": a short name, 2 to 4 words, Title Case (e.g. "Voice Dictation", "Computer Use UI")
  "key": one string copied exactly from the list
  "what": one sentence of at most 16 words saying what it adds, plain English, present tense,
          no hype, no guessing beyond what the names say
Return [] if nothing is user-facing.

Strings:
{strings}"""


def summarize(app, old, new, strings):
    """[(feature, key, what)] from Gemini, or None if there is no key or the call fails."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    empty, listed = 0, rank(strings)[:700]
    body = json.dumps({
        "contents": [{"parts": [{"text": _PROMPT.format(app=app, old=old, new=new,
                                                        strings="\n".join(listed))}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }).encode()
    for model in ("gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest"):
        url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model)
        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                res = json.loads(r.read())
            text = res["candidates"][0]["content"]["parts"][0]["text"]
            items = json.loads(text)
        except Exception as e:
            why = ""
            if hasattr(e, "read"):
                try:
                    why = json.loads(e.read()).get("error", {}).get("message", "")
                except Exception:
                    pass
            print("  ! feature summary with %s failed: %s %s" % (model, str(e)[:80], why[:300]))
            continue
        out = []
        for it in items if isinstance(items, list) else []:
            if not isinstance(it, dict):
                continue
            k = str(it.get("key", "")).strip()
            if k in strings and it.get("feature") and it.get("what"):
                out.append((str(it["feature"])[:40], k, str(it["what"])[:160]))
        if out:
            return out[:6]
        print("  %s found nothing to report in %s %s" % (model, app, new))
        empty += 1
        if empty == 2:
            return []  # two models agree
    return [] if empty else None


def bullets(app, old, new, strings, last_try=False):
    """Items for the alert card: (name, detail). None: no AI model answered, ask again later."""
    s = summarize(app, old, new, strings)
    for wait in (20, 60) + ((120, 180) if last_try else ()):
        if s is not None or not os.environ.get("GEMINI_API_KEY"):
            break
        time.sleep(wait)  # all models busy: usually over in a minute or two
        s = summarize(app, old, new, strings)
    if s is not None:
        if not s:
            print("  nothing user-facing, top strings:", ", ".join(rank(strings)[:12]))
        return [(f, "%s · %s" % (k, w)) for f, k, w in s]
    if os.environ.get("GEMINI_API_KEY") and not last_try:
        return None
    top = [x for x in rank(strings) if _score(x) >= 6][:8]
    return [(x, RAW) for x in top]
