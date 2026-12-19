"""Web apps (Gemini, AI Studio, Grok, ChatGPT, Z.ai, Kimi, Doubao...): the
JavaScript each site sends to the browser is scanned on every new deploy.

Two kinds of finds:
- model names (also hidden ones that are not selectable yet)
- new interface text in English, which is how unreleased features show up
  ("Start a group chat") before they are switched on.

Script files have content hashes in their names, so only files not seen
before are downloaded.
"""
import re
import urllib.parse

from .. import config
from ..util import BROWSER_UA, extract_model_ids, http_get

NAME = "web_apps"
MAX_FILES = 300

_SRC = re.compile(r'<script[^>]+src="([^"]+)"|<link[^>]+rel="(?:modulepreload|preload)"[^>]+href="([^"]+\.js[^"]*)"')
# relative chunk paths mentioned inside a script ("assets/Chat-AbC123.js")
_CHUNK = re.compile(r'["\'(]((?:\./|/)?(?:assets|static/js|_next/static/chunks)/[\w./-]+?\.js)["\')]')
# interface text: 3 to 12 words, starts with a capital letter, plain letters
_TEXT = re.compile(r'["\'`]([A-Z][a-z\'’]+(?: [A-Za-z][A-Za-z\'’-]*){2,11}[.!?…]?)["\'`]')
_SKIP_TEXT = re.compile(r"(?i)lorem|copyright|all rights reserved|cookie|javascript|"
                        # developer messages, not interface text
                        r"stylesheet|template|config|component|callback|promise|undefined|"
                        r"\bnull\b|instance|invalid|expected|deprecated|polyfill|render|element|"
                        r"\bnode\b|module|payload|schema|handler|listener|iframe|\bdom\b|script|"
                        r"function|argument|parameter|property|attribute|initiali|seriali|"
                        r"\bparse|provider|\bhook\b|\bref\b|\bobject\b|\barray\b|boolean|"
                        r"must be|should be|not supported|not implemented|not found|"
                        r"(?:^| )(?:the|of|and|to|a|in)(?: |$)(?:the|of|and|to|a|in)(?: |$)")


def _get(url):
    return http_get(url, {"User-Agent": BROWSER_UA, "Accept": "*/*"}, timeout=30,
                    retries=2).decode("utf-8", "replace")


def _scripts(page_url, html):
    out = []
    for a, b in _SRC.findall(html):
        u = a or b
        if u.startswith("//"):
            u = "https:" + u
        out.append(urllib.parse.urljoin(page_url, u))
    return [u for u in dict.fromkeys(out) if ".js" in u and "cloudflareinsights" not in u
            and "googletagmanager" not in u and "challenge.js" not in u]


def _ui_text(js):
    out = set()
    for t in _TEXT.findall(js):
        if len(t) <= 90 and not _SKIP_TEXT.search(t) and not re.search(r"[A-Z]{2}|\d", t[1:]):
            out.add(t)
    return out


def collect(prev):
    prev = prev or {}
    cur, errors = {}, []
    for label, page, follow, texts in config.WEB_APPS:
        try:
            html = _get(page)
        except Exception as e:
            errors.append("%s: %s" % (label, str(e)[:80]))
            continue
        queue, done = _scripts(page, html), set()
        while queue and len(done) < MAX_FILES:
            url = queue.pop(0)
            if url in done:
                continue
            done.add(url)
            fkey = "_file:%s:%s" % (label, url.split("?")[0])
            if fkey in prev:
                cur[fkey] = prev[fkey]
                continue  # same file name = same content
            try:
                js = _get(url)
            except Exception as e:
                errors.append("%s %s: %s" % (label, url.rsplit("/", 1)[-1][:40], str(e)[:40]))
                continue
            cur[fkey] = {"id": "", "silent": True, "group": label}
            if follow:
                base = url.rsplit("/", 1)[0] + "/"
                root = base.split("/assets/")[0] + "/" if "/assets/" in base else base
                for ref in _CHUNK.findall(js):
                    nxt = urllib.parse.urljoin(root if ref.startswith(("assets/", "static/")) else base, ref)
                    if nxt not in done:
                        queue.append(nxt)
            for mid in extract_model_ids(js, mode="text"):
                cur["%s:id:%s" % (label, mid)] = {
                    "id": mid, "name": mid, "detail": "%s web app code" % label, "url": page,
                    "group": label, "title": "New model ID in %s web app" % label}
            for text in (_ui_text(js) if texts else ()):
                cur["%s:text:%s" % (label, text.lower())] = {
                    "id": "text:" + text.lower(), "name": text, "detail": "%s web app" % label,
                    "url": page, "group": label, "org": label,
                    "title": "New text in %s web app" % label}
    if errors:
        print("  web app warnings:", "; ".join(errors[:12]))
    if not cur:
        raise RuntimeError("; ".join(errors) or "no web app scanned")
    return cur
