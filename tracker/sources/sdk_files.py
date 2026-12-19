"""Model-ID lists inside official SDK and CLI source files."""
from .. import config
from ..util import extract_model_ids, http_get

NAME = "sdk_files"


def collect(prev):
    cur, errors = {}, []
    for repo, branch, path in config.SDK_FILES:
        raw = "https://raw.githubusercontent.com/%s/%s/%s" % (repo, branch, path)
        try:
            text = http_get(raw).decode("utf-8", "replace")
        except Exception as e:
            errors.append("%s/%s: %s" % (repo, path, e))
            # keep the old IDs of this file so a failed fetch never looks like news later
            for k, v in (prev or {}).items():
                if k.startswith(repo + ":" + path + ":"):
                    cur[k] = v
            continue
        for mid in extract_model_ids(text, mode="list"):
            cur["%s:%s:%s" % (repo, path, mid)] = {
                "id": mid,
                "name": mid,
                "detail": path.rsplit("/", 1)[-1],
                "url": "https://github.com/%s/blob/%s/%s" % (repo, branch, path),
                "group": repo,
                "title": "New model ID in SDK · %s" % repo,
            }
    if errors and not cur:
        raise RuntimeError("; ".join(errors))
    return cur
