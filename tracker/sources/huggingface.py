"""New public model repos from the big labs' Hugging Face organisations."""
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
                "url": "https://huggingface.co/" + mid,
                "group": org,
                "title": "New Hugging Face repo · %s" % org,
            }
    if errors and not cur:
        raise RuntimeError("; ".join(errors))
    return cur
