"""Track new YouTube interviews. Keep older view samples separate from new alerts."""
import random
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .. import config
from ..util import BROWSER_UA

NAME = "interviews"
FEED = "https://www.youtube.com/feeds/videos.xml?"


def in_window(published, now):
    return timedelta(0) <= now - published < timedelta(days=config.INTERVIEW_WINDOW_DAYS)


def _views(n):
    return "%.1fM" % (n / 1e6) if n >= 1e6 else "%dK" % (n // 1000) if n >= 1000 else str(n)


def _age(published, now):
    h = (now - published).total_seconds() / 3600
    return "%d hours ago" % max(1, h) if h < 48 else "%d days ago" % (h // 24)


def _parse(xml):
    root = ET.fromstring(xml)
    if root.tag.split("}")[-1] != "feed":
        raise ValueError("not an Atom feed")
    out = []
    for entry in root.findall("{*}entry"):
        stats = entry.find(".//{*}statistics")
        views = stats.get("views", "") if stats is not None else ""
        vid = entry.findtext("{*}videoId", "").strip()
        title = entry.findtext("{*}title", "").strip()
        try:
            published = datetime.fromisoformat(entry.findtext("{*}published", "").strip())
        except ValueError:
            continue
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) and title and published.tzinfo:
            out.append({"vid": vid, "title": title, "published": published.isoformat(),
                        "views": int(views) if views.isdecimal() else None})
    if not out:
        raise ValueError("empty or unreadable feed")
    return out


def _get(query):
    # Retry at the channel level rather than sleeping repeatedly on a broken playlist.
    req = urllib.request.Request(FEED + query, headers={"User-Agent": BROWSER_UA})
    with urllib.request.urlopen(req, timeout=6) as res:
        return _parse(res.read(3 * 1024 * 1024))


def _reason(exc):
    return "HTTP %d" % exc.code if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__


def _entries(channel):
    """Do not let a broken channel feed prevent reading the independent long-video feed."""
    rows, failures = {}, []

    def read(query):
        try:
            items = _get(query)
        except Exception as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                if not rows:
                    raise
                return False
            failures.append(_reason(exc))
            return False
        for item in items:
            old = rows.get(item["vid"])
            if not old or old["views"] is None:
                rows[item["vid"]] = item
        return bool(items)

    primary = "channel_id=" + channel
    ok = read(primary)
    read("playlist_id=UULF" + channel[2:])
    via = "RSS"
    if not ok:
        via = "uploads"
        if not read("playlist_id=UU" + channel[2:]):
            time.sleep(random.uniform(0.6, 1.4))
            via = "retry" if read(primary) else "long only"
    if rows:
        return list(rows.values()), via
    from .yt_fallback import channel_entries
    try:
        return channel_entries(channel), "page"
    except Exception as exc:
        raise RuntimeError("RSS %s; page %s" % ("/".join(sorted(set(failures))), _reason(exc))) from None


def _fetch(target):
    label, channel = target
    try:
        items, via = _entries(channel)
        return label, items, via, None
    except Exception as exc:
        return label, [], "", str(exc)[:110]


def collect(prev):
    now = datetime.now(timezone.utc)
    samples = {}
    cur = {"_watch": {"id": "interviews:watch", "name": "watch", "group": "interviews",
                      "silent": True, "samples": samples}}
    errors, recovered = [], []
    with ThreadPoolExecutor(8) as pool:
        feeds = list(pool.map(_fetch, config.INTERVIEW_CHANNELS))
    for label, items, via, error in feeds:
        if error:
            errors.append("%s: %s" % (label, error))
            continue
        if via != "RSS":
            recovered.append("%s (%s)" % (label, via))
        for item in items:
            title, vid, views = item["title"], item["vid"], item["views"]
            # Only match titles. Descriptions often name unrelated guests.
            who = [(n, o) for n, o, rx in config.INTERVIEW_PEOPLE if re.search(rx, title.lower())]
            if not who:
                continue
            published = datetime.fromisoformat(item["published"])
            if published > now or views is None:
                continue
            samples[vid] = dict(item, channel=label)
            if views < config.INTERVIEW_MIN_VIEWS or not in_window(published, now):
                continue
            org = " ".join(dict.fromkeys(o for _, o in who))
            person = " & ".join(n for n, _ in who[:3])
            cur["yt:" + vid] = {
                "id": "interview " + org, "org": org, "group": "interviews", "always": True,
                "name": title, "url": "https://www.youtube.com/watch?v=" + vid,
                "detail": "%s views · %s · %s" % (_views(views), label, _age(published, now)),
                "title": "Interview taking off · %s" % person,
                "published": published.isoformat(),
            }
    read = len(feeds) - len(errors)
    print("  interviews: %d/%d channels; fallback: %s" % (read, len(feeds), ", ".join(recovered) or "none"))
    for show, playlist, org, who in config.INTERVIEW_SHOWS:
        try:
            items = _get("playlist_id=" + playlist)
        except Exception as exc:
            if getattr(exc, "code", None) == 429:
                errors.append("%s: HTTP 429" % show)
                continue
            from .yt_fallback import playlist_entries
            try:
                items = playlist_entries(playlist)
                print("  interviews: %s recovered via playlist page" % show)
            except Exception as backup:
                errors.append("%s: %s; page %s" % (show, _reason(exc), _reason(backup)))
                continue
        for item in items:
            vid = item["vid"]
            published = datetime.fromisoformat(item["published"])
            if not in_window(published, now):
                continue
            cur["yt:" + vid] = {
                "id": "interview " + org, "org": org, "group": "interviews", "always": True,
                "name": item["title"], "url": "https://www.youtube.com/watch?v=" + vid,
                "detail": "%s views · %s · %s" % (_views(item["views"] or 0), show, _age(published, now)),
                "title": "Interview · %s" % show, "who": who, "published": published.isoformat(),
            }
    if errors:
        print("  interviews warnings:", "; ".join(errors))
    if not read and not any(k.startswith("yt:") for k in cur):
        raise RuntimeError("; ".join(errors) or "no feeds")
    return cur
