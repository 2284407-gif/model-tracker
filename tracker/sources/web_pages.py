"""Public web pages (official docs, pricing, Chinese platforms, leaderboards,
download pages): every model ID on the page is recorded, new ones reported."""
from .. import config
from ..util import BROWSER_UA, extract_model_ids, http_get

NAME = "web_pages"


def collect(prev):
    cur, errors = {}, []
    for label, url in config.WEB_PAGES:
        try:
            body = http_get(url, {"User-Agent": BROWSER_UA, "Accept": "text/html,*/*"},
                            timeout=30, retries=2).decode("utf-8", "replace")
        except Exception as e:
            errors.append("%s: %s" % (label, str(e)[:80]))
            continue
        for mid in extract_model_ids(body, mode="text"):
            cur["%s:%s" % (label, mid)] = {
                "id": mid,
                "name": mid,
                "detail": label,
                "url": url,
                "group": label,
                "title": "New model ID on %s" % label,
            }
    if errors:
        print("  page warnings:", "; ".join(errors))
    if not cur:
        raise RuntimeError("; ".join(errors) or "no model IDs on any page")
    return cur
