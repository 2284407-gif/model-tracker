import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import config

UA = "model-tracker/1.0"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/140.0 Safari/537.36")
ET = ZoneInfo("America/New_York")


def http_get(url, headers=None, timeout=60, retries=3):
    h = {"User-Agent": UA}
    h.update(headers or {})
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (404, 401, 403):
                raise
        except Exception as e:  # network hiccup
            last = e
        time.sleep(2 * (attempt + 1))
    raise last


def get_json(url, headers=None, timeout=60):
    return json.loads(http_get(url, headers, timeout).decode("utf-8"))


def github_headers():
    h = {"Accept": "application/vnd.github+json"}
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        h["Authorization"] = "Bearer " + tok
    return h


_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])((?:%s)(?:\d+(?:\.\d+)?)?)-([a-z0-9](?:[a-z0-9.\-]{0,48}[a-z0-9])?)(?![A-Za-z0-9_/])"
    % "|".join(config.MODEL_ID_FAMILIES),
    re.IGNORECASE,
)
# Compiled programs store strings back to back ("claude-sonnet-5-6AZURE_USERNAME"),
# so in binaries a lower-case ID may also end, or start, at an upper-case letter.
_ID_RE_BIN = re.compile(
    r"(?<![a-z0-9_./-])((?:%s)(?:\d+(?:\.\d+)?)?)-([a-z0-9](?:[a-z0-9.\-]{0,48}[a-z0-9])?)(?![a-z0-9_/])"
    % "|".join(config.MODEL_ID_FAMILIES),
)
# Things that look like model IDs but are not.
_NOISE = re.compile(
    r"(\.(js|ts|json|md|py|png|svg|txt|css|html|map|mjs|cjs|rs|gz|zip|exe)$)|"
    r"(-(test|tests|mock|example|placeholder|foo|bar|key|keys|server|client|error)$)|"
    r"(^gpt-?tokenizer)|(^phi-?node)|(^gemini-cli)|(^codex-(cli|app|exec|linux|mcp|api))|"
    r"(^claude-(code|desktop|ai-|team|export|prompt))|"
    r"(-(models|series|limits|price|pricing|family|overview|docs|guide|card|changelog|notes|changes|updates?|migration|deprecations?|announcement)$)|"
    r"(-and-)|(^ring-)|(^step-(forward|backward|back|over|into|out|in|up|down|by)\b)|"
    r"(^command-(?!a\b|a-|r\b|r-|r7b))|(^o\d+-[a-z0-9]{1,2}$)",
    re.IGNORECASE,
)
# Words that make a dash-segment look like a model tier or codename.
_TIER = set("""
pro flash lite mini nano max ultra preview exp experimental latest turbo opus sonnet
haiku fable mythos astra sol luna terra live omni banana base it instruct chat coder
vision audio realtime search deep research image tts transcribe thinking reasoning
high low medium xhigh minimal codex spark glimmer muse robotics embedding fast
hydrogen helium lithium beryllium boron carbon nitrogen oxygen fluorine neon sodium
magnesium aluminum silicon phosphorus sulfur chlorine argon potassium calcium
titanium iron cobalt nickel copper zinc gallium krypton silver tin iodine xenon
platinum gold mercury lead radon uranium
""".split())
_SEG_OK = re.compile(r"^(\d+(\.\d+)*[a-z]{0,2}|v\d+(\.\d+)*|[a-z]\d+(\.\d+)?[a-z]?|r\d+)$")
# Inside compiled programs strings run together, so every segment must be clean.
_SEG_BIN = re.compile(r"^(\d+(\.\d+)*[a-z]{0,2}|[avrk]\d+(\.\d+)?[a-z]?|\d{6,8})$")


def _model_like(suffix, binary=False):
    segs = suffix.split("-")
    if any(len(s) > 14 for s in segs):
        return False
    if binary:
        return all(s in _TIER or _SEG_BIN.match(s) for s in segs)
    words = [s for s in segs if s not in _TIER and not _SEG_OK.match(s)]
    if len(words) >= 3 and len(words) == len(segs) - 1 and not re.search(r"\d+(\.\d+)?[bm]$|\d{4}", suffix):
        return False  # "codex-selected-capability-root-v1": a code name, not a model
    return any(s in _TIER or _SEG_OK.match(s) for s in segs)


def _literals():
    out = []
    for f in config.MODEL_ID_FAMILIES:
        out += ["o%d" % d for d in range(1, 10)] if f == "o[1-9]" else [f]
    return sorted(out, key=len, reverse=True)


# Cheap first pass for large files: the full pattern is slow on hundreds of MB,
# so only the short windows where a family name is followed by "-" are checked.
_PRE = re.compile("(?:%s)[0-9.]*-" % "|".join(_literals()))


def _candidate_windows(text):
    low = text.lower()
    spans = []
    for m in _PRE.finditer(low):
        s, e = max(0, m.start() - 1), m.start() + 100
        if spans and s <= spans[-1][1]:
            spans[-1][1] = e
        else:
            spans.append([s, e])
    return "\n".join(text[s:e] for s, e in spans)


def extract_model_ids(text, mode="text"):
    """Return model-like IDs found in text (lower case).

    mode="list": files that only list models; any family-prefixed name counts.
    mode="text": source code and bundles; needs a version number or tier word.
    mode="binary": compiled programs; every dash-segment must look clean.
    """
    out = set()
    if len(text) > 200_000:
        text = _candidate_windows(text)
    matches = list(_ID_RE.finditer(text))
    if mode == "binary":
        matches += _ID_RE_BIN.finditer(text)
    for m in matches:
        fam, suffix = m.group(1).lower(), m.group(2).lower().rstrip(".-")
        s = fam + "-" + suffix
        if len(s) < 5 or _NOISE.search(s):
            continue
        if mode == "list":
            if not (_model_like(suffix) or re.fullmatch(r"[a-z]{3,12}", suffix)):
                continue
        elif mode == "binary":
            if not _model_like(suffix, binary=True):
                continue
        elif not (_model_like(suffix) or (re.search(r"[a-z]\d", fam) and not re.fullmatch(r"o\d", fam))):
            continue  # "llama4-scout": a versioned family name is enough in text
        out.add(s)
    return out


_ID_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-/")


def scan_stream(fileobj, mode, found, chunk=8 * 1024 * 1024):
    """Model IDs from a large file read in chunks. Each chunk is cut between
    words so an ID split across two chunks is never read as a shorter one."""
    tail = ""
    while True:
        block = fileobj.read(chunk)
        if not block:
            found |= extract_model_ids(tail, mode=mode)
            return found
        text = tail + (block.decode("latin-1") if isinstance(block, bytes) else block)
        cut = max(0, len(text) - 96)
        stop = max(0, cut - 300)
        while cut > stop and text[cut - 1] in _ID_CHARS:
            cut -= 1
        found |= extract_model_ids(text[:cut], mode=mode)
        tail = text[cut:]


COMPANIES = [
    ("Anthropic", "#d97757", r"claude|opus|sonnet|haiku|fable|mythos|anthropic"),
    ("OpenAI", "#10a37f", r"\bgpt|codex|sora|chatgpt|openai|\bo[1-9]\b"),
    ("Google", "#4285f4", r"gemini|gemma|veo|imagen|google|helium|hydrogen|nano.banana"),
    ("SpaceXSI", "#9aa0a6", r"grok|xai|spacex"),
    ("Meta", "#0866ff", r"llama|muse|meta-|facebook"),
    ("Qwen", "#615ced", r"qwen|qwq|alibaba|\bwan[ -]?\d|wan-ai"),
    ("DeepSeek", "#4d6bfe", r"deepseek"),
    ("Zhipu", "#3859ff", r"glm|zai-org|zhipu|\bzai\b"),
    ("Moonshot", "#3b82f6", r"kimi|moonshot"),
    ("MiniMax", "#e2167e", r"minimax|hailuo"),
    ("ByteDance", "#325ab4", r"doubao|seedance|seedream|seed-?oss|bytedance"),
    ("Tencent", "#0052d9", r"hunyuan|tencent"),
    ("Baidu", "#2932e1", r"ernie|baidu|paddle"),
    ("Xiaomi", "#ff6900", r"mimo|xiaomi"),
    ("Meituan", "#e5a800", r"longcat|meituan"),
    ("StepFun", "#5b5bd6", r"\bstep-?\d|stepfun"),
    ("Ant Group", "#1677ff", r"\bling-|\bring-|inclusionai"),
    ("Shanghai AI Lab", "#2f6fde", r"internlm|internvl|intern-s|opengvlab"),
    ("Mistral", "#fa520f", r"mistral|magistral|devstral|codestral|pixtral|ministral|voxtral"),
    ("NVIDIA", "#76b900", r"nemotron|nvidia"),
    ("Microsoft", "#00a4ef", r"\bphi\b|phi-?\d|microsoft"),
    ("Amazon", "#ff9900", r"\bnova\b|amazon|bedrock"),
    ("IBM", "#0f62fe", r"granite|ibm"),
    ("Ai2", "#f0529c", r"olmo|molmo|allenai"),
    ("Cohere", "#39594d", r"command-a|\baya\b|cohere"),
    ("Liquid AI", "#7b61ff", r"\blfm|liquid"),
    ("LG AI", "#a50034", r"exaone|lgai"),
    ("Perplexity", "#20808d", r"sonar|perplexity"),
    ("Black Forest Labs", "#6b7280", r"\bflux|black-forest"),
    ("Kuaishou", "#ff4906", r"kling|kwai|\bkat-"),
]


def company_of(text):
    t = text.lower()
    for name, color, pat in COMPANIES:
        if re.search(pat, t):
            return name, color
    return "Other", "#f0b232"


def now_utc():
    return datetime.now(timezone.utc)


def fmt_et(dt=None):
    dt = (dt or now_utc()).astimezone(ET)
    return dt.strftime("%d %b %Y · %H:%M ET")
