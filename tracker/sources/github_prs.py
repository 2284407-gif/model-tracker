"""Pull requests in SDKs and inference engines whose titles name a model."""
import re

from .. import config
from ..util import extract_model_ids, get_json, github_headers

NAME = "github_prs"

_WORDS = re.compile(
    r"(?<![a-z0-9])(%s)" % "|".join(re.escape(w) for w in config.MODEL_WORDS),
    re.IGNORECASE,
)


def collect(prev):
    cur, errors = {}, []
    for repo in config.GITHUB_PR_REPOS:
        url = ("https://api.github.com/repos/%s/pulls?state=all&sort=created"
               "&direction=desc&per_page=50" % repo)
        try:
            prs = get_json(url, github_headers())
        except Exception as e:
            errors.append("%s: %s" % (repo, e))
            continue
        for pr in prs:
            title = (pr.get("title") or "").strip()
            if not title or not _WORDS.search(title):
                continue
            ids = sorted(extract_model_ids(title))
            state = "merged" if pr.get("merged_at") else pr.get("state", "")
            cur["%s#%s" % (repo, pr["number"])] = {
                "id": title,
                "name": title,
                "detail": "#%s · %s%s" % (pr["number"], state,
                                         (" · " + ", ".join(ids)) if ids else ""),
                "url": pr.get("html_url", ""),
                "group": repo,
                "title": "Model PR · %s" % repo,
            }
    if errors and not cur:
        raise RuntimeError("; ".join(errors))
    return cur
