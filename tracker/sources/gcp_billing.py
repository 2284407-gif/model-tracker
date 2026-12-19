"""Google Cloud Billing catalogue: price lines (SKUs) for Gemini API and Vertex AI.
New models often get price lines here before launch. Needs GOOGLE_CLOUD_API_KEY
(an API key from a Google Cloud project with the Cloud Billing API enabled)."""
import os
from urllib.parse import quote

from ..util import get_json

NAME = "gcp_billing"
BASE = "https://cloudbilling.googleapis.com/v1/"
WANTED = ("gemini api", "vertex ai", "generative language api")


def _pages(path, key, field):
    out, token = [], ""
    for _ in range(50):
        url = "%s%s?key=%s&pageSize=5000%s" % (BASE, path, quote(key),
                                               "&pageToken=" + quote(token) if token else "")
        data = get_json(url, timeout=120)
        out += data.get(field, [])
        token = data.get("nextPageToken", "")
        if not token:
            break
    return out


def _price(sku):
    try:
        pi = sku["pricingInfo"][0]["pricingExpression"]
        rate = pi["tieredRates"][-1]["unitPrice"]
        usd = int(rate.get("units", 0) or 0) + rate.get("nanos", 0) / 1e9
        unit = pi.get("usageUnitDescription", "")
        if usd == 0:
            return "free"
        return "$%s per %s" % (("%.6f" % usd).rstrip("0").rstrip("."), unit)
    except (KeyError, IndexError, TypeError):
        return ""


def collect(prev):
    key = os.environ.get("GOOGLE_CLOUD_API_KEY")
    if not key:
        return {}
    services = [s for s in _pages("services", key, "services")
                if (s.get("displayName") or "").lower() in WANTED]
    if not services:
        raise RuntimeError("Gemini API / Vertex AI services not found in billing catalogue")
    cur = {}
    for svc in services:
        sname = svc["displayName"]
        for sku in _pages(svc["name"] + "/skus", key, "skus"):
            desc = sku.get("description") or ""
            cur["%s/%s" % (svc["serviceId"], sku.get("skuId"))] = {
                "id": desc.lower(),
                "name": desc,
                "detail": " · ".join(x for x in (_price(sku), sname) if x),
                "url": "",
                "group": sname,
                "title": "Google Cloud Billing · %s" % sname,
            }
    return cur
