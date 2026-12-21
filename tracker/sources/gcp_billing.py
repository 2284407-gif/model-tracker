"""Google Cloud Billing catalogue: price lines (SKUs) for Gemini API and Vertex AI.
New models often get price lines here before launch. Needs GOOGLE_CLOUD_API_KEY
(an API key from a Google Cloud project with the Cloud Billing API enabled)."""
import os
import re
from urllib.parse import quote

from ..util import get_json

NAME = "gcp_billing"
BASE = "https://cloudbilling.googleapis.com/v1/"
BASE2 = "https://cloudbilling.googleapis.com/v2beta/"  # newer catalogue; may list SKUs before v1
V2_PRICE_LOOKUPS = 150
WANTED = ("gemini api", "vertex ai", "generative language api")


def _pages(path, key, field, base=BASE, extra=""):
    out, token = [], ""
    for _ in range(50):
        url = "%s%s?key=%s&pageSize=5000%s%s" % (base, path, quote(key), extra,
                                                 "&pageToken=" + quote(token) if token else "")
        data = get_json(url, timeout=120)
        out += data.get(field, [])
        token = data.get("nextPageToken", "")
        if not token:
            break
    return out


def _usd(sku):
    """(price in USD of the paid tier, usage unit) or (None, "")."""
    try:
        pi = sku["pricingInfo"][0]["pricingExpression"]
        rate = pi["tieredRates"][-1]["unitPrice"]
        return int(rate.get("units", 0) or 0) + rate.get("nanos", 0) / 1e9, pi.get("usageUnitDescription", "")
    except (KeyError, IndexError, TypeError):
        return None, ""


def _usd2(price):
    """v2beta Price -> (USD of the top tier per unitDescription, unitDescription) or (None, "")."""
    try:
        rate = price.get("rate") or {}
        lp = rate["tiers"][-1]["listPrice"]
        usd = int(lp.get("units", 0) or 0) + (lp.get("nanos", 0) or 0) / 1e9
        info = rate.get("unitInfo") or {}
        unit = info.get("unitDescription") or info.get("unit") or ""
        return usd, unit
    except (KeyError, IndexError, TypeError, ValueError):
        return None, ""


def _fmt_price(usd, unit):
    if usd is None:
        return ""
    if usd == 0:
        return "free"
    return "$%s per %s" % (("%.9f" % usd).rstrip("0").rstrip("."), unit)


def _v2_extra(services, key, known, prev):
    """SKUs the v2beta catalogue lists that v1 does not have yet: [(svc, sku_id, desc, usd, unit)]."""
    out, lookups = [], 0
    for svc in services:
        flt = "&filter=" + quote('service="services/%s"' % svc["serviceId"])
        rows = _pages("skus", key, "skus", base=BASE2, extra=flt)
        print("  v2beta %s: %d SKUs" % (svc["displayName"], len(rows)))
        for sku in rows:
            sid = sku.get("skuId") or (sku.get("name") or "").split("/")[-1]
            if not sid or (svc["serviceId"], sid) in known:
                continue
            old = prev.get("%s/%s" % (svc["serviceId"], sid)) or {}
            usd, unit = old.get("usd"), old.get("unit", "")
            if usd is None and lookups < V2_PRICE_LOOKUPS:
                lookups += 1
                try:
                    usd, unit = _usd2(get_json("%sskus/%s/price?key=%s" % (BASE2, quote(sid), quote(key)),
                                               timeout=30))
                except Exception as e:  # a missing price still gives a card
                    print("  v2beta price %s: %s" % (sid, e))
            out.append((svc, sid, sku.get("displayName") or "", usd, unit))
    return out


def _price(sku):
    usd, unit = _usd(sku)
    if usd is None:
        return ""
    if usd == 0:
        return "free"
    return "$%s per %s" % (("%.9f" % usd).rstrip("0").rstrip("."), unit)


# ---------- one summary card per model ----------

_FAMILIES = r"gemini|gemma|veo|imagen|lyria|chirp|claude|llama|mistral|codestral|jamba|qwen|deepseek|kimi|glm|minimax|gpt"
_STOP = set("""text image images video audio global regional input output tokens token predictions
prediction batch cached cache caching online us eu asia long context character characters generation
second seconds per count with for - priority flex offpeak off-peak contributor storage hours hour
thinking grounding search requests request tuning training""".split())
_MODEL = re.compile(r"\b(%s)\b((?: [a-z0-9][a-z0-9.\-]*)*)" % _FAMILIES)


def model_of(desc):
    """'Generate content input token count gemini helium text flex' -> 'gemini helium'."""
    m = _MODEL.search(desc.lower())
    if not m:
        return None
    words = [m.group(1)]
    for w in m.group(2).split():
        if w in _STOP:
            break
        words.append(w)
    return " ".join(words)


def _title(model):
    up = {"gpt": "GPT", "glm": "GLM", "tts": "TTS", "oss": "OSS"}
    return " ".join(up.get(w, w if re.search(r"\d", w) else w.capitalize()) for w in model.split())


def _kind(desc):
    """(io, tier) for a text-token SKU, or None for anything else."""
    d = desc.lower()
    if "storage" in d or "long" in d or "tuning" in d or "grounding" in d:
        return None
    if re.search(r"\b(image|video|audio)\b", d) and not re.search(r"\btext\b", d):
        return None
    io = "cached" if re.search(r"cached|caching", d) else "input" if "input" in d else \
        "output" if "output" in d else None
    if not io:
        return None
    for tier in ("priority", "batch", "flex", "contributor"):
        if tier in d:
            return io, tier
    if re.search(r"off-?peak", d):
        return io, "offpeak"
    return io, "standard"


def _per_m(usd, unit):
    u = unit.lower()
    if "count" in u or "token" in u:
        mult = 1e6 / (1000 if "1k" in u or "1000" in u else 1e6 if "1m" in u or "million" in u else 1)
        return usd * mult
    return None


def _fmt(v):
    if v is None:
        return "?"
    whole, frac = ("%.4f" % v).split(".")
    frac = frac.rstrip("0").ljust(2, "0")
    return "$%s.%s" % (whole, frac)


ROWS = [("std", "Standard", "standard"), ("cached", "Cached input", None),
        ("batch", "Batch", "batch"), ("flex", "Flex", "flex"), ("priority", "Priority", "priority")]


def summarize(skus):
    """skus: [(service name, description, usd, unit)] -> {model: summary}."""
    out = {}
    for sname, desc, usd, unit in skus:
        m = model_of(desc)
        if not m:
            continue
        o = out.setdefault(m, {"count": 0, "services": {}, "prices": {}})
        o["count"] += 1
        o["services"][sname] = o["services"].get(sname, 0) + 1
        k = _kind(desc)
        pm = _per_m(usd, unit) if usd is not None else None
        if not k or pm is None:
            continue
        io, tier = k
        # prefer the Gemini API price, then Vertex AI global, then anything
        rank = 0 if sname.lower() != "vertex ai" else 1 if "regional" not in desc.lower() else 2
        key = (io, "standard" if io == "cached" and tier == "standard" else tier)
        if key not in o["prices"] or rank < o["prices"][key][1]:
            o["prices"][key] = (pm, rank)
    return out


def _io_text(i, o):
    parts = [("%s input" % _fmt(i)) if i is not None else "", ("%s output" % _fmt(o)) if o is not None else ""]
    return " · ".join(x for x in parts if x) + " per 1M tokens"


def _rows(summary):
    p = {k: v[0] for k, v in summary["prices"].items()}
    tiers = {t: (p.get(("input", t)), p.get(("output", t))) for _, _, t in ROWS if t}
    rows = []
    for rid, label, tier in ROWS:
        if rid == "cached":
            v = p.get(("cached", "standard"))
            if v is not None:
                rows.append((rid, label, "%s per 1M tokens" % _fmt(v), {"cached": v}))
            continue
        i, o = tiers[tier]
        if i is None and o is None:
            continue
        if rid == "flex" and tiers["flex"] == tiers["batch"]:
            continue  # shown as "Batch & Flex"
        if rid == "batch" and tiers["flex"] == tiers["batch"]:
            label = "Batch & Flex"
        rows.append((rid, label, _io_text(i, o), {"in": i, "out": o}))
    return rows


def _model_items(skus, prev):
    cur = {}
    for m, summ in summarize(skus).items():
        name = _title(m)
        svc = " · ".join("%d %s" % (n, s) for s, n in sorted(summ["services"].items(),
                                                            key=lambda x: (-x[1], x[0])))
        subline = "%d SKUs · %s" % (summ["count"], svc)
        base = {"group": "models", "url": "", "always": True, "org": m,
                "title": "New price list · %s" % name, "subline": subline}
        rows = _rows(summ)
        # the card is the price rows; a model without token prices gets a one-line card instead
        cur["model:%s" % m] = dict(base, id="model:" + m, name=name, detail=subline, order=0,
                                   silent=bool(rows))
        for n, (rid, label, text, vals) in enumerate(rows):
            k = "model:%s:%s" % (m, rid)
            cur[k] = dict(base, id=k, name=label, detail=text, order=n + 1, vals=vals)
            old = (prev.get(k) or {}).get("vals")
            if old and any(old.get(x) is not None and vals.get(x) is not None
                           and abs(old[x] - vals[x]) > 1e-9 for x in vals):
                parts = ["%s %s → %s" % ({"in": "input", "out": "output"}.get(x, x),
                                         _fmt(old.get(x)), _fmt(vals[x])) for x in vals
                         if old.get(x) is not None and abs(old[x] - vals[x]) > 1e-9]
                ck = "change:%s:%s:%s" % (m, rid, ",".join("%.9f" % (vals[x] or 0) for x in sorted(vals)))
                cur[ck] = dict(base, id=ck, name=label, detail=" · ".join(parts) + " per 1M tokens",
                               title="Price change · %s" % name, order=n + 1)
    return cur


def collect(prev):
    prev = prev or {}
    key = os.environ.get("GOOGLE_CLOUD_API_KEY")
    if not key:
        return {}
    services = [s for s in _pages("services", key, "services")
                if (s.get("displayName") or "").lower() in WANTED]
    if not services:
        raise RuntimeError("Gemini API / Vertex AI services not found in billing catalogue")
    cur, skus, known = {}, [], set()
    for svc in services:
        sname = svc["displayName"]
        for sku in _pages(svc["name"] + "/skus", key, "skus"):
            desc = sku.get("description") or ""
            usd, unit = _usd(sku)
            skus.append((sname, desc, usd, unit))
            known.add((svc["serviceId"], sku.get("skuId")))
            # single price lines are kept as a record only; the alert is the per-model card
            cur["%s/%s" % (svc["serviceId"], sku.get("skuId"))] = {
                "id": desc.lower(), "name": desc, "silent": True, "group": sname,
                "detail": " · ".join(x for x in (_price(sku), sname) if x),
                "title": "Google Cloud Billing · %s" % sname,
            }
    print("  v1: %d SKUs" % len(skus))
    try:
        extra = _v2_extra(services, key, known, prev)
    except Exception as e:  # v1 keeps working if v2beta fails
        print("  v2beta failed: %s" % e)
        extra = []
    if extra:
        print("  v2beta only: %d SKUs, e.g. %s" % (len(extra), "; ".join(x[2] for x in extra[:5])))
    for svc, sid, desc, usd, unit in extra:
        sname = svc["displayName"]
        skus.append((sname, desc, usd, unit))
        cur["%s/%s" % (svc["serviceId"], sid)] = {
            "id": desc.lower(), "name": desc, "silent": True, "group": sname,
            "detail": " · ".join(x for x in (_fmt_price(usd, unit), sname) if x),
            "title": "Google Cloud Billing · %s" % sname, "usd": usd, "unit": unit,
        }
    cur.update(_model_items(skus, prev))
    return cur
