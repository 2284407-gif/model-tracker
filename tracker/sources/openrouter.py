"""New models listed on OpenRouter (public API, no key needed)."""
from ..util import get_json

NAME = "openrouter"


def _per_million(v):
    try:
        x = float(v) * 1_000_000
    except (TypeError, ValueError):
        return None
    if x == 0:
        return "free"
    if x >= 100:
        return "$%.0f" % x
    t = "%.4f" % x
    whole, frac = t.split(".")
    frac = frac.rstrip("0").ljust(2, "0")
    return "$%s.%s" % (whole, frac)


def _stealth(mid, m):
    """Cloaked test models: listed under openrouter/ or described as stealth."""
    text = " ".join(str(m.get(k) or "") for k in ("name", "description")).lower()
    return mid.startswith("openrouter/") or "stealth" in text or "cloaked" in text


def collect(prev):
    data = get_json("https://openrouter.ai/api/v1/models")["data"]
    cur = {}
    for m in data:
        mid = m.get("id")
        if not mid:
            continue
        p = m.get("pricing") or {}
        pin, pout = _per_million(p.get("prompt")), _per_million(p.get("completion"))
        parts = []
        if pin and pout:
            parts.append("free" if pin == pout == "free" else "%s in · %s out per 1M" % (pin, pout))
        if m.get("context_length"):
            n = int(m["context_length"])
            parts.append(("%gM context" % round(n / 1048576, 1)) if n >= 1000000
                         else "%dK context" % (n // 1000))
        cur[mid] = {
            "id": mid,
            "name": m.get("name") or mid,
            "detail": " · ".join(parts),
            "url": "https://openrouter.ai/" + mid,
            "group": "OpenRouter",
            "title": ("Stealth model on OpenRouter" if _stealth(mid, m) else "New model on OpenRouter"),
        }
    return cur
