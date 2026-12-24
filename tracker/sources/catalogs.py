"""Public model catalogues: gateways and hosts that list every model they serve
(LiteLLM price list, Vercel AI Gateway, Hugging Face providers, DeepInfra...)."""
import json
import re

from .. import config
from ..util import BROWSER_UA, company_of, extract_model_ids, http_get

NAME = "catalogs"

_VENDOR = re.compile(r"^(?:[a-z]{2,6}(?:-[a-z]+)?\.)?(?:anthropic|meta|amazon|mistral|"
                     r"cohere|ai21|deepseek|qwen|openai|writer|google|moonshot|minimax|zai|"
                     r"moonshotai|twelvelabs|stability)\.(?=[a-z])")


def _fal_model(full):
    """fal.ai names end in what the endpoint does, not in the model:
    'fal_ai/minimax/h3-max/text-to-video/loop' -> 'h3-max', 'fal_ai/meshy/v7.1/retexture' -> 'meshy-v7.1'."""
    segs = [s for s in full.lower().split("/")[1:]
            if s != "fal-ai" and "-to-" not in s and not re.fullmatch(r"\d+-x-\d+|low|medium|high|auto", s)]
    at = next((i for i, s in enumerate(segs) if re.search(r"\d", s)), None)
    if at is None:
        return "-".join(segs[:3]) or full.lower()
    end = at + 1
    while end < len(segs) and re.search(r"\d", segs[end]):
        end += 1
    if re.fullmatch(r"v?\d[\d.]*", segs[at]) and at:
        at -= 1  # a bare version number needs the name before it
    return "-".join(segs[at:end])


def bare_id(full):
    """'bedrock/us.anthropic.claude-x-v1:0' -> 'claude-x-v1'."""
    if full.startswith("fal_ai/"):
        return _fal_model(full)
    s = full.lower().rsplit("/", 1)[-1]
    s, vendor = _VENDOR.subn("", s)
    if vendor:
        s = re.sub(r"-v\d+$", "", s.split(":", 1)[0])  # Bedrock 'claude-x-v1:0'
    s = s.split(":", 1)[0].split("@", 1)[0]
    s = re.sub(r"^(?:databricks|accounts)-", "", s)
    return s.strip("-.") or full.lower()


def _entries(kind, data):
    if kind == "litellm":
        for k, v in data.items():
            if k == "sample_spec" or not isinstance(v, dict):
                continue
            yield k, " · ".join(x for x in (v.get("litellm_provider"), v.get("mode")) if x)
    elif kind == "deepinfra":
        for v in data:
            yield v.get("model_name", ""), v.get("type") or ""
    else:
        for v in data.get("data", []):
            yield v.get("id", ""), v.get("owned_by") or v.get("name") or ""


def collect(prev):
    cur, errors = {}, []
    fal_known = {_fal_model(v["name"]) for v in (prev or {}).values()
                 if v.get("name", "").startswith("fal_ai/")}
    for label, url, kind, curated in config.CATALOGS:
        try:
            data = json.loads(http_get(url, {"User-Agent": BROWSER_UA}, timeout=60, retries=2))
        except Exception as e:
            errors.append("%s: %s" % (label, str(e)[:80]))
            continue
        for full, info in _entries(kind, data):
            if not full:
                continue
            mid = bare_id(full)
            known = company_of(full)[0] != "Other" or extract_model_ids(" %s " % mid, mode="list")
            if not known and not (curated and re.search(r"\d", mid)):
                continue  # community fine-tune, or a tool endpoint rather than a model
            cur["%s:%s" % (label, full)] = {
                "id": mid,
                "name": full,
                "detail": " · ".join(x for x in (label, info) if x),
                "url": url,
                "group": label,
                "title": "New model on %s" % label,
            }
            if full.startswith("fal_ai/") and mid in fal_known and "%s:%s" % (label, full) not in prev:
                cur["%s:%s" % (label, full)]["silent"] = True  # one more endpoint of a known model
    if errors:
        print("  catalog warnings:", "; ".join(errors))
    if not cur:
        raise RuntimeError("; ".join(errors) or "no catalog entries")
    return cur
