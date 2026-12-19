"""Model lists from each lab's own API. A provider is checked only when its key
is set as a repository secret; the others are skipped quietly."""
import os

from ..util import get_json

NAME = "apis"

# name, key env var, url, extra headers, how the key is sent, base-URL override env var
PROVIDERS = [
    ("OpenAI", "OPENAI_API_KEY", "https://api.openai.com/v1/models", {}, "bearer", None),
    ("Anthropic", "ANTHROPIC_API_KEY", "https://api.anthropic.com/v1/models?limit=1000",
     {"anthropic-version": "2023-06-01"}, "x-api-key", None),
    ("Gemini API", "GEMINI_API_KEY",
     "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000", {}, "query", None),
    ("SpaceXSI", "XAI_API_KEY", "https://api.x.ai/v1/models", {}, "bearer", "XAI_MODELS_URL"),
    ("Mistral", "MISTRAL_API_KEY", "https://api.mistral.ai/v1/models", {}, "bearer", None),
    ("DeepSeek", "DEEPSEEK_API_KEY", "https://api.deepseek.com/models", {}, "bearer", None),
    # international keys work on .ai, mainland keys on .cn
    ("Moonshot", "MOONSHOT_API_KEY", ("https://api.moonshot.ai/v1/models",
                                      "https://api.moonshot.cn/v1/models"), {}, "bearer", None),
    ("Zhipu", "ZHIPU_API_KEY", "https://api.z.ai/api/paas/v4/models", {}, "bearer", None),
    ("Qwen", "DASHSCOPE_API_KEY",
     "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/models", {}, "bearer", None),
    ("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1/models", {}, "bearer", None),
    ("Together", "TOGETHER_API_KEY", "https://api.together.xyz/v1/models", {}, "bearer", None),
    ("Fireworks", "FIREWORKS_API_KEY",
     "https://api.fireworks.ai/inference/v1/models?pageSize=200", {}, "bearer", None),
    ("Cerebras", "CEREBRAS_API_KEY", "https://api.cerebras.ai/v1/models", {}, "bearer", None),
]


def _items(data):
    if isinstance(data, list):
        return data
    for k in ("data", "models", "items"):
        if isinstance(data.get(k), list):
            return data[k]
    return []


def _fetch(url, key, headers, auth):
    h = dict(headers)
    if auth == "bearer":
        h["Authorization"] = "Bearer " + key
    elif auth == "x-api-key":
        h["x-api-key"] = key
    out, token = [], None
    for _ in range(20):  # follow pages (Gemini uses nextPageToken)
        u = url
        if auth == "query":
            u += ("&" if "?" in u else "?") + "key=" + key
        if token:
            u += "&pageToken=" + token
        data = get_json(u, h)
        out += _items(data)
        token = data.get("nextPageToken") if isinstance(data, dict) else None
        if not token:
            break
    return out


def collect(prev):
    cur, errors = {}, []
    for name, env, url, headers, auth, url_env in PROVIDERS:
        key = os.environ.get(env)
        if not key:
            continue
        url = os.environ.get(url_env, url) if url_env else url
        try:
            models = None
            for i, u in enumerate(url if isinstance(url, tuple) else (url,)):
                try:
                    models = _fetch(u, key, headers, auth)
                    break
                except Exception:
                    if i == len(url) - 1 if isinstance(url, tuple) else True:
                        raise
        except Exception as e:
            errors.append("%s: %s" % (name, e))
            for k, v in (prev or {}).items():  # keep old IDs on a failed call
                if v.get("group") == name:
                    cur[k] = v
            continue
        for m in models:
            mid = m.get("id") or m.get("name") or ""
            mid = mid.split("/")[-1] if mid.startswith(("models/", "accounts/")) else mid
            if not mid:
                continue
            label = m.get("display_name") or m.get("displayName") or ""
            cur["%s/%s" % (name, mid)] = {
                "id": mid.lower(),
                "name": mid,
                "detail": " · ".join(x for x in (label if label != mid else "", name + " API") if x),
                "url": "",
                "group": name,
                "title": "New model in %s API" % name,
            }
    if errors:
        print("  api warnings:", "; ".join(errors))
        if not cur:
            raise RuntimeError("; ".join(errors))
    return cur
