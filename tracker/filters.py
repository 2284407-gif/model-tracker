"""Decide which new items are worth a message.

The rule of thumb: an item is sent only if it names a model nobody has seen
yet, or it is something that is news by itself (an anonymous Arena codename, a
stealth model, a launch post, new interface text for a named feature).

"Seen" is kept as model "cores": the ID without dates, quantisation tags,
effort levels and other variant words, with dots written as dashes, so
gpt-6.3-astra-2026-12-19, gpt-6-3-astra-max and GPT 6.3 Astra are all the same
model as gpt-6.3-astra.
"""
import re
from datetime import date, timedelta

from . import config
from .util import _TIER, company_of, extract_model_ids

VARIANT = set("""
input output tokens token cached cache batch instruct it chat base hf gguf awq gptq fp8
fp4 nvfp4 int4 int8 w4a16 w8a8 bnb mlx onnx 4bit 8bit amd rocm latest default preview exp
experimental high low medium max xhigh minimal none fast us eu global wm thinking reasoning
non nonreasoning online free beta stable dev customtools tee highspeed lightning
""".split())
_DATE = re.compile(r"^(20\d\d\d{2,4}|\d{4}|\d{6}|\d{8})$")
_QUANT = re.compile(r"^(q\d.*|\d+bit|bf16|f16|fp16|w\d+a\d+|exl\d.*|mlx.*|bnb.*)$")
_FAM = re.compile(r"^(?:%s)(?:\d+(?:\.\d+)?)?$" % "|".join(config.MODEL_ID_FAMILIES))
_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9.]*|\d[\w.]*")

# Pull requests that tune or fix an existing model are not news.
_PR_NOISE = re.compile(
    r"(?i)\b(rocm|kernel|kernels|fix|fixes|bug|perf|optimi[sz]e|refactor|test|tests|bench|"
    r"ci|doc|docs|lora|quant|quantization|fp8|fp4|nvfp4|cuda|triton|cleanup|revert|typo|"
    r"chore|tp\d|ep\d|dp\d|serving|routes?|speed ?up|faster|memory|cache)\b|\[(misc|ci|doc|"
    r"bugfix|perf|kernel|rocm|hardware|amd|xpu|cpu|tpu)\]")
# Posts and release notes that announce something.
_LAUNCH = re.compile(
    r"(?i)\b(introduc\w*|launch\w*|announc\w*|now available|available (?:now|today|in)|"
    r"rolling out|roll out|releas\w*|preview|beta|new model|meet\b|early access|waitlist|"
    r"coming soon|is here|open[- ]source[sd]?)\b")
# Interface text worth a look: sounds like something not released yet.
_UI_KEYWORDS = re.compile(
    r"(?i)\b(beta|preview|coming soon|early access|waitlist|labs|experimental|introducing|"
    r"new model|research preview|try (?:the )?new|now available|rolling out|limited time)\b")
_SMALL = {"a", "an", "the", "and", "or", "to", "of", "in", "on", "for", "with", "your", "you", "is"}


def core(mid):
    s = mid.lower().strip().rsplit("/", 1)[-1]
    s = re.sub(r"-20\d\d-\d\d-\d\d$", "", s)
    s = re.sub(r"(?<=\d)\.(?=\d)", "-", s)
    s = s.replace("_", "-").replace(" ", "-")
    segs = [x for x in s.split("-") if x]
    while len(segs) > 2 and (segs[-1] in VARIANT or _DATE.match(segs[-1]) or _QUANT.match(segs[-1])):
        segs.pop()
    return "-".join(segs)


def mentions(text):
    """Model names in free text: 'GPT 6.3 Astra', 'MiniMax-M3.1', 'qwen4-72b'."""
    out = set(extract_model_ids(" %s " % text, mode="text"))
    toks = _TOKEN.findall(text)
    for i, t in enumerate(toks):
        if not _FAM.match(t.lower()):
            continue
        parts = [t.lower()]
        for nxt in toks[i + 1:i + 4]:
            n = nxt.lower().rstrip(".")
            if re.match(r"^[a-z]?\d", n) or n in _TIER:
                parts.append(n)
            else:
                break
        if len(parts) > 1 and any(re.search(r"\d", p) for p in parts):
            out.add("-".join(parts))
    return out


def cores_of(source, it):
    if it.get("silent") or it.get("always"):
        return set()
    text = " ".join(str(it.get(k) or "") for k in ("name", "id"))
    found = {core(m) for m in mentions(text)} | {core(m) for m in it.get("mentions", [])}
    mid = it.get("id", "")
    if mid and not mid.startswith(("text:", "post:")) and " " not in mid and source not in (
            "github_prs", "gcp_billing", "news"):
        found.add(core(mid))
    return {c for c in found if c}


def _novel(cores, seen):
    # hosts spell the same model gpt-6-luna-decision and gpt-6-luna-decisions
    fresh = [c for c in cores if c not in seen and c + "s" not in seen
             and not (re.search(r"[a-z]{4,}s$", c) and c[:-1] in seen)]
    seen |= set(cores)
    return bool(fresh)


# Community remixes of someone else's model: never a new model from a lab.
_COMMUNITY = re.compile(
    r"(?i)(abliterated|uncensored|merge[ds]?\b|-gguf|gguf\b|lora\b|finetuned?|fine-tuned?|"
    r"distill(ed)?-|heretic|huihui|roleplay|\brp\b|nsfw|-exl\d|quantized|-awq|-gptq|mlx-community|"
    r"bartowski|unsloth|thebloke|lmstudio-community|nousresearch/hermes)")


_QUOTA_NOISE = re.compile(r"^(?=[a-z0-9]*\d)[a-z0-9]{6,12}$|^xyz-\d+$|^gqi-cst-|e2e|-test\b|^test-|"
                          r"playground|^fake-|^gdm-eval|^gdm-lc-eval|^kdxlq$", re.I)


# Compressed copies that a lab uploads next to the real weights.
_SMALLER = re.compile(r"(?i)[-_.](int[248]|fp[48]|nvfp4|w\d+a\d+|q\d\w*|[48]-?bit|gguf|awq|gptq|bnb|"
                      r"onnx|mlx|openvino|coreml|smoothquant|rtn)(?=[-_.]|$)")


def compressed(it):
    return bool(_SMALLER.search(str(it.get("id", ""))))


def weights_key(it):
    return "hf:" + core(str(it.get("id", "")))


def _first_weights(it, seen):
    """True when a lab puts out weights of its own model that was already known from an
    API, an app or a leaderboard. That is news of its own, once per model."""
    key = weights_key(it)
    if key in seen or compressed(it):
        return False
    # an old repo can surface in the list when a newer one is deleted
    if it.get("created", "") < str(date.today() - timedelta(days=45)):
        return False
    org, _, repo = str(it.get("id", "")).partition("/")
    maker = company_of(repo)[0]
    if maker != "Other" and maker != company_of(org)[0]:
        return False  # someone else's model, such as nvidia/Qwen4-...
    seen.add(key)
    it["known"] = True
    return True


def useful(source, it, seen):
    """True if the item should be sent. Adds what it names to `seen`."""
    name = it.get("name", "")
    if _COMMUNITY.search(name + " " + str(it.get("id", ""))) and not it.get("always"):
        return False
    text = name + " " + str(it.get("id", ""))
    cores = {core(m) for m in mentions(text)} | {core(m) for m in it.get("mentions", [])}
    if it.get("always"):
        return True  # app feature changes, new Google Cloud price sets: news by themselves
    if source == "arena":
        seen |= cores
        return True  # every new checkpoint is news, including a new build of a known name
    if source == "openrouter":
        if "stealth" in it.get("title", "").lower():
            return True
        cores.add(core(it["id"]))
        return _novel(cores, seen)
    if source == "github_prs":
        if _PR_NOISE.search(name):
            seen |= cores
            return False
        return bool(cores) and _novel(cores, seen)
    if source == "gcp_quotas":
        # every new quota name is news (the list is baselined), except hashes and test entries
        seen |= cores
        mixed = re.fullmatch(r"[A-Za-z0-9]{8,12}", name) and name != name.lower()  # qgsAKtKtlw
        return not (_QUOTA_NOISE.search(it.get("id", "")) or mixed)
    if source == "gcp_billing":
        return bool(cores) and _novel(cores, seen)
    if source == "help_centers":
        return True  # new help articles and added sentences are news by themselves
    if source == "news":
        if it.get("group", "").endswith("releases"):
            return bool(cores) and _novel(cores, seen)  # app updates: only new model names
        novel = _novel(cores, seen) if cores else False
        return novel or bool(_LAUNCH.search(name))
    if source == "web_apps" and str(it.get("id", "")).startswith("text:"):
        if cores and _novel(cores, seen):
            return True
        if _UI_KEYWORDS.search(name):
            return True
        words = [w for w in name.split()[1:] if w.lower() not in _SMALL]
        caps = [w for w in words if w[:1].isupper()]
        # a named feature inside a normal sentence ("Try Deep Think in Gemini");
        # Title Case buttons ("Download The App") do not count
        return bool(caps) and len(caps) <= len(words) / 2
    if source == "huggingface":
        cores.add(core(it["id"]))
        if _novel(cores, seen):
            seen.add(weights_key(it))
            return True
        return _first_weights(it, seen)
    # model ID sources: the model itself must be new
    cores.add(core(it.get("id", "")))
    return _novel({c for c in cores if c}, seen)
