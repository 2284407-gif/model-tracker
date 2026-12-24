"""New public model repos from the big labs' Hugging Face organisations."""
import re
from urllib.parse import quote

from .. import config
from ..util import get_json

NAME = "huggingface"


def collect(prev):
    cur, errors = {}, []
    for org in config.HF_ORGS:
        url = ("https://huggingface.co/api/models?author=%s&sort=createdAt"
               "&direction=-1&limit=60" % quote(org))
        try:
            items = get_json(url)
        except Exception as e:  # keep going; this org's old keys stay in state
            errors.append("%s: %s" % (org, e))
            continue
        for m in items:
            mid = m.get("id") or m.get("modelId")
            if not mid:
                continue
            tag = m.get("pipeline_tag") or ""
            created = (m.get("createdAt") or "")[:10]
            cur[mid] = {
                "id": mid,
                "name": mid,
                "detail": " · ".join(x for x in (tag, created) if x),
                "created": created,
                "url": "https://huggingface.co/" + mid,
                "group": org,
                "title": "New Hugging Face repo · %s" % org,
            }
    if errors and not cur:
        raise RuntimeError("; ".join(errors))
    return cur


_WEIGHTS = re.compile(r"(?i)\.(safetensors|gguf|bin|pt|pth|ckpt|onnx|msgpack|h5|nemo)$")


def _count(n):
    for size, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if n >= size:
            return ("%.1f" % (n / size)).rstrip("0").rstrip(".") + unit
    return str(n)


def add_weights(it):
    """Look inside the repo. If the weights are there, turn the item into an "Open
    weights" alert and return True. False: no weight files (yet). None: could not tell."""
    try:
        m = get_json("https://huggingface.co/api/models/" + quote(it["id"]))
        if not any(_WEIGHTS.search(f.get("rfilename", "")) for f in m.get("siblings") or []):
            return False
        bits = ["downloadable weights"]
        total = (m.get("safetensors") or {}).get("total")
        if isinstance(total, int) and total >= 1e6:
            bits.append(_count(total) + " params")
        lic = [t[8:] for t in m.get("tags") or [] if t.startswith("license:")]
        if lic and lic[0] not in ("other", "unknown"):
            bits.append("license " + lic[0])
    except Exception as e:
        print("  ! could not look inside a repo:", str(e)[:80])
        return None
    it["title"] = "Open weights on Hugging Face"
    it["detail"] = " · ".join(bits)
    return True
