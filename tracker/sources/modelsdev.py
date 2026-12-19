"""models.dev: open catalogue of models across ~60 providers (OpenAI to tiny
inference hosts). A model ID is reported the first time any provider lists it."""
from ..util import get_json

NAME = "modelsdev"


def _price(cost):
    if not isinstance(cost, dict):
        return ""
    i, o = cost.get("input"), cost.get("output")
    if i is None or o is None:
        return ""
    if i == 0 and o == 0:
        return "free"
    return "$%s in · $%s out per 1M" % (("%g" % i), ("%g" % o))


def collect(prev):
    data = get_json("https://models.dev/api.json")
    cur = {}
    for pid, prov in data.items():
        if not isinstance(prov, dict):
            continue
        pname = prov.get("name") or pid
        for mid, m in (prov.get("models") or {}).items():
            if not isinstance(m, dict):
                continue
            parts = [pname]
            p = _price(m.get("cost"))
            if p:
                parts.append(p)
            if m.get("release_date"):
                parts.append("released " + str(m["release_date"]))
            bare = mid.split("/")[-1].lower()
            cur["%s/%s" % (pid, mid)] = {
                "id": bare,
                "name": m.get("name") or mid,
                "detail": " · ".join(parts),
                "url": "https://models.dev",
                "group": pid,
                "title": "New model in models.dev",
            }
    if not cur:
        raise RuntimeError("models.dev returned no models (format changed?)")
    return cur
