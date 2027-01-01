"""Help centres of the big AI apps: new articles and real text changes.

Release notes only cover what a company chooses to announce. Rules that change
quietly (age checks, limits, plans, data sharing) land in ordinary help articles
instead, so every article listed in each help centre's sitemap is read again in
turn (about an hour for a full round) and its text compared with the last read.

Each entry in config.HELP_CENTERS is a dict: label, org (company word),
start (a sitemap .xml, or a home page whose category pages are walked),
articles (article URL pattern), lists (category page pattern, when walking),
query (added when reading an article, e.g. ?hl=en) and delay (seconds between
requests, for sites that ask for one).
An alert is sent when
- a new article shows up in the sitemap ("New help article"), or
- an article's text gained sentences it did not have before ("Help article
  updated"), with the first new sentences as the detail. Edits that only remove
  or reformat text are recorded quietly.
"""
import hashlib
import html as htmllib
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from .. import config
from ..util import BROWSER_UA, http_get

NAME = "help_centers"
HEADERS = {"User-Agent": BROWSER_UA, "Accept": "text/html,application/xml,*/*"}


def _get(url):
    return http_get(url, HEADERS, timeout=30, retries=2).decode("utf-8", "replace")


def sitemap(url, pattern, depth=0):
    """{article url: lastmod or ""} from a sitemap or a sitemap index."""
    body = _get(url)
    rx = re.compile(pattern)
    out = {}
    if re.search(r"<sitemapindex\b", body, flags=re.I) and depth < 2:
        for loc in re.findall(r"<sitemap>\s*<loc>([^<]+)</loc>", body, flags=re.I):
            try:
                out.update(sitemap(htmllib.unescape(loc.strip()), pattern, depth + 1))
            except Exception:
                continue
        return out
    for block in re.findall(r"<url>(.*?)</url>", body, flags=re.S | re.I):
        loc = re.search(r"<loc>([^<]+)</loc>", block, flags=re.I)
        if not loc:
            continue
        u = htmllib.unescape(loc.group(1).strip())
        if rx.search(u):
            mod = re.search(r"<lastmod>([^<]+)</lastmod>", block, flags=re.I)
            out[u] = mod.group(1).strip() if mod else ""
    return out


def _text(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", htmllib.unescape(s)).strip()


def read_article(body):
    """(title, sentences) of an article page; only the article body is compared."""
    title = re.search(r"<h1\b[^>]*>(.*?)</h1>", body, flags=re.S | re.I)
    if not title:
        title = re.search(r"<title[^>]*>(.*?)</title>", body, flags=re.S | re.I)
    title = _text(title.group(1)) if title else ""
    title = re.sub(r"\s*[|·-]\s*(?:[\w .]+ )?(?:Help Center|Help|Support)\s*$", "", title, flags=re.I)
    s = re.sub(r"<(script|style|noscript|svg|nav|header|footer|form)\b.*?</\1>", " ", body,
               flags=re.S | re.I)
    main = (re.search(r"<article\b.*?</article>", s, flags=re.S | re.I)
            or re.search(r"<main\b.*?</main>", s, flags=re.S | re.I))
    s = main.group(0) if main else s
    s = re.sub(r"</(?:p|li|h\d|tr|div|td|th)>|<br\s*/?>", "\n", s, flags=re.I)
    sentences = []
    for line in s.split("\n"):
        line = _text(line)
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", line):
            part = part.strip()
            if _RELATIVE.search(part):
                continue  # "Updated: 6 days ago", "Written by ..." change on their own
            if 12 <= len(part) <= 600 and not re.fullmatch(r"[\W\d_]+", part):
                sentences.append(part)
    return title[:160], sentences


_RELATIVE = re.compile(r"^(?:updated|last updated|written by|posted)\b|\b\d+\s+(?:minute|hour|day|week|month|year)s?\s+ago\b|\bin the last (?:hour|\d+ minutes)\b", re.I)


def _h(sentence):
    norm = re.sub(r"\W+", " ", sentence.lower()).strip()
    return hashlib.md5(norm.encode("utf-8")).hexdigest()[:10]


def _pick(urls, lastmod, prev_art, n):
    """Articles to read this run: new ones and changed lastmod first, then the
    ones read longest ago."""
    def order(u):
        old = prev_art.get(u)
        if old is None:
            return (0, 0)
        if lastmod.get(u) and lastmod[u] != old.get("lastmod", ""):
            return (1, old.get("checked", 0))
        return (2, old.get("checked", 0))
    return sorted(urls, key=order)[:n]


def _meaningful(sentence):
    """Added text worth an alert: a real sentence, not a new related-link title."""
    return bool(re.search(r"[.!?:)]$", sentence)) or len(sentence.split()) >= 8


def crawl(start, articles, lists, delay=0.0, limit=150):
    """{article url: ""} by walking a help centre's category pages."""
    rx_a, rx_l = re.compile(articles), re.compile(lists)
    todo, seen, out = [start], {start}, {}
    while todo and len(seen) <= limit:
        page = todo.pop(0)
        try:
            body = _get(page)
        except Exception:
            if page == start:
                raise
            continue
        for href in re.findall(r'href="([^"#]+)"', body):
            u = urllib.parse.urljoin(page, htmllib.unescape(href)).split("?")[0]
            if rx_a.search(u):
                out[u] = ""
            elif rx_l.search(u) and u not in seen:
                seen.add(u)
                todo.append(u)
        if delay:
            time.sleep(delay)
    return out


def _listing(c, marker, now):
    """(articles, marker fields). Sitemaps are read every run; crawled help
    centres are walked again once an hour."""
    if c["start"].endswith(".xml"):
        return sitemap(c["start"], c["articles"]), {}
    if marker and marker.get("all") and now - marker.get("crawled", 0) < 3600:
        return {u: "" for u in marker["all"]}, {"all": marker["all"], "crawled": marker["crawled"]}
    found = crawl(c["start"], c["articles"], c["lists"], c.get("delay", 0))
    return found, {"all": sorted(found), "crawled": now}


def collect(prev):
    prev = prev or {}
    cur, errors = {}, []
    per_run = getattr(config, "HELP_ARTICLES_PER_RUN", 40)
    now = int(time.time())
    for c in config.HELP_CENTERS:
        label, company = c["label"], c["org"]
        prefix = "%s:" % label
        marker = prev.get(prefix + "_sitemap")
        try:
            listed_now, extra = _listing(c, marker, now)
        except Exception as e:
            errors.append("%s: %s" % (label, str(e)[:80]))
            continue
        if not listed_now:
            errors.append("%s: no articles listed" % label)
            continue
        prev_art = {v["url"]: v for k, v in prev.items()
                    if k.startswith(prefix) and v.get("kind") == "article"}
        listed = set(marker["urls"]) if marker else None
        cur[prefix + "_sitemap"] = dict({"id": "help-sitemap:" + label, "name": label,
                                         "detail": c["start"], "url": c["start"], "group": label,
                                         "org": company, "kind": "sitemap", "silent": True,
                                         "title": "", "urls": sorted(_h(u) for u in listed_now)},
                                        **extra)
        todo = _pick(list(listed_now), listed_now, prev_art, c.get("per_run", per_run))
        query, delay = c.get("query", ""), c.get("delay", 0)

        def fetch(u):
            try:
                if delay:
                    time.sleep(delay)
                return u, read_article(_get(u + query))
            except Exception as e:
                return u, e

        with ThreadPoolExecutor(max_workers=1 if delay else 6) as pool:
            results = list(pool.map(fetch, todo))
        failed = 0
        for u, res in results:
            old = prev_art.get(u)
            if isinstance(res, Exception):
                failed += 1
                continue
            title, sentences = res
            hashes = sorted({_h(x) for x in sentences})
            if not sentences:
                failed += 1
                continue
            item = {"id": "help:" + u, "name": title or u.rsplit("/", 1)[-1].replace("-", " "),
                    "detail": label, "url": u, "group": label, "org": company,
                    "title": "New help article · %s" % label, "kind": "article",
                    "sents": hashes, "lastmod": listed_now.get(u, ""), "checked": now}
            if old is not None or listed is None or _h(u) in listed:
                item["silent"] = True  # already listed: only text changes are news
            if old is not None:
                before = set(old.get("sents") or [])
                added = [x for x in sentences if _h(x) not in before and _meaningful(x)]
                if before and added:
                    digest = hashlib.md5(" ".join(hashes).encode()).hexdigest()[:10]
                    cur["%supd:%s:%s" % (prefix, u, digest)] = {
                        "id": "help-upd:%s:%s" % (u, digest), "name": item["name"],
                        "detail": " / ".join(a[:220] for a in added[:2]),
                        "url": u, "group": label, "org": company,
                        "title": "Help article updated · %s" % label, "kind": "update",
                        "checked": now,
                    }
            cur[prefix + u] = item
        if todo and failed == len(todo):
            errors.append("%s: could not read any article" % label)
    if errors:
        print("  help centre warnings:", "; ".join(errors))
    if not cur and errors:
        raise RuntimeError("; ".join(errors))
    return cur
