"""Model IDs that models.dev saw in a provider's API but did not add.

Its sync bot opens a pull request per provider. The description lists, as "Skipped
remote IDs", the models the API returned without any public details: often names
still in testing, such as gemini-4-cobalt-m-eap."""
import re

from ..util import get_json, github_headers

NAME = "sync_notes"

REPO = "anomalyco/models.dev"  # was sst/models.dev
FIRST_PAGES = 5  # the first run looks further back, so old names are not reported later
# Labs whose own API is read. The judge may not drop these.
LABS = {"google", "google vertex", "vertex", "openai", "anthropic", "xai", "mistral", "deepseek",
        "moonshot ai", "moonshot", "alibaba", "zhipu ai", "z.ai", "minimax", "meta", "cohere"}

_TITLE = re.compile(r"(?i)\bsync\b.*?\bupdate\s+(.+?)\s+model catalog")
_HEAD = re.compile(r"^#{2,4}\s+(.+?)\s*$")
_LIST = re.compile(r"(?i)\bremote ids?:\s*(.+)$")
_ID = re.compile(r"`([A-Za-z0-9][\w.:/@+-]{2,99})`")


def notes(title, body):
    """(provider, model ID) pairs from one pull request."""
    m = _TITLE.search(title or "")
    provider = by_title = m.group(1) if m else ""
    for line in (body or "").splitlines():
        h = _HEAD.match(line.strip())
        if h:
            provider = by_title or h.group(1)
            continue
        found = _LIST.search(line)
        if found and provider:
            for mid in _ID.findall(found.group(1)):
                yield provider, mid


def collect(prev):
    cur, prs = {}, 0
    for page in range(1, 2 if prev else FIRST_PAGES + 1):
        batch = get_json("https://api.github.com/repos/%s/pulls?state=all&sort=updated"
                         "&direction=desc&per_page=100&page=%d" % (REPO, page), github_headers())
        prs += len(batch)
        for pr in batch:
            if not (pr.get("user") or {}).get("login", "").endswith("[bot]"):
                continue  # anyone can write a pull request, only the sync bot reads the APIs
            for provider, mid in notes(pr.get("title"), pr.get("body")):
                cur.setdefault("%s/%s" % (provider.lower(), mid.lower()), {
                    "id": mid.split("/")[-1].lower(),
                    "name": mid,
                    "detail": "%s API · not in models.dev yet" % provider,
                    "url": pr.get("html_url", ""),
                    # one group for all: a lab whose list turns up later must not be
                    # taken for a new target and recorded without an alert
                    "group": REPO,
                    "org": provider,
                    "title": "New model ID in the provider API",
                    "must_send": provider.lower() in LABS,
                })
        if len(batch) < 100:
            break
    print("  Google: %s" % (", ".join(v["name"] for v in cur.values() if v["org"].lower() == "google") or "no list in these PRs"))
    if not prs:
        raise RuntimeError("no pull requests returned")
    return cur
