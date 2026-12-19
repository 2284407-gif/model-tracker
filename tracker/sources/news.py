"""Official blogs, release notes and changelogs: every new post is reported.

Each entry in config.NEWS is (label, url, kind, pattern):
- kind "feed": RSS or Atom
- kind "links": HTML page; posts are links whose path matches pattern
- kind "headings": HTML page; posts are <h2>/<h3> headings (release notes)
"""
import html as htmllib
import re
import urllib.parse

from .. import config
from ..filters import mentions
from ..util import BROWSER_UA, http_get

NAME = "news"


def _clean(s):
    s = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", htmllib.unescape(s)).strip()


def _feed(body):
    for block in re.findall(r"<(?:item|entry)\b.*?</(?:item|entry)>", body, flags=re.S | re.I):
        title = re.search(r"<title[^>]*>(.*?)</title>", block, flags=re.S | re.I)
        link = (re.search(r"<link[^>]*href=\"([^\"]+)\"", block, flags=re.I)
                or re.search(r"<link>(.*?)</link>", block, flags=re.S | re.I))
        if title:
            body = re.search(r"<(?:content|description|summary)[^>]*>(.*?)</(?:content|description|summary)>",
                             block, flags=re.S | re.I)
            yield (_clean(title.group(1)), _clean(link.group(1)) if link else "",
                   _clean(body.group(1))[:20000] if body else "")


def _links(page, body, pattern):
    rx = re.compile(pattern)
    for href, inner in re.findall(r'<a[^>]+href="([^"#?]+)"[^>]*>(.*?)</a>', body, flags=re.S | re.I):
        url = urllib.parse.urljoin(page, href)
        if not rx.search(urllib.parse.urlparse(url).path):
            continue
        text = _clean(inner)
        if len(text) < 4:
            text = urllib.parse.urlparse(url).path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
        yield text[:140], url, ""


def _headings(page, body):
    for tag, inner in re.findall(r"<(h[23])\b[^>]*>(.*?)</\1>", body, flags=re.S | re.I):
        text = _clean(inner)
        if 4 <= len(text) <= 140:
            yield text, page, ""


def collect(prev):
    cur, errors = {}, []
    for label, url, kind, pattern in config.NEWS:
        try:
            body = http_get(url, {"User-Agent": BROWSER_UA, "Accept": "*/*"}, timeout=30,
                            retries=2).decode("utf-8", "replace")
        except Exception as e:
            errors.append("%s: %s" % (label, str(e)[:80]))
            continue
        if kind == "feed":
            posts = _feed(body)
        elif kind == "links":
            posts = _links(url, body, pattern)
        else:
            posts = _headings(url, body)
        n = 0
        for title, link, content in posts:
            key = "%s:%s" % (label, link if kind != "headings" else title.lower())
            if key in cur:
                continue
            n += 1
            cur[key] = {"id": "post:" + key, "name": title, "detail": label, "url": link or url,
                        "group": label, "org": label, "title": "New post · %s" % label}
            if content:
                found = sorted(mentions(content))[:20]
                if found:
                    cur[key]["mentions"] = found
        if n == 0:
            errors.append("%s: no posts found" % label)
    if errors:
        print("  news warnings:", "; ".join(errors))
    if not cur:
        raise RuntimeError("; ".join(errors) or "no posts")
    return cur
