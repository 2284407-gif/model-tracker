"""Interviews with AI leaders (config.INTERVIEW_PEOPLE) that are taking off on YouTube.

Reads the public RSS feeds of each channel (everything, and long videos only: a feed has
just the last 15, and shorts push interviews out of the first one) in config.INTERVIEW_CHANNELS (the feed
carries the view count), keeps videos whose title names one of
config.INTERVIEW_PEOPLE, and reports a video once it is younger than
config.INTERVIEW_MAX_AGE_DAYS and has at least config.INTERVIEW_MIN_VIEWS views.
"""
import html as htmllib
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .. import config
from ..util import BROWSER_UA, http_get

NAME = "interviews"
FEED = "https://www.youtube.com/feeds/videos.xml?"


def _text(block, tag):
    m = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), block, flags=re.S)
    return htmllib.unescape(m.group(1)).strip() if m else ""


def _views(n):
    return "%.1fM" % (n / 1e6) if n >= 1e6 else "%dK" % (n // 1000) if n >= 1000 else str(n)


def _age(published, now):
    h = (now - published).total_seconds() / 3600
    return "%d hours ago" % max(1, h) if h < 48 else "%d days ago" % (h // 24)


def _get(query):
    return re.findall(r"<entry>.*?</entry>", http_get(
        FEED + query, {"User-Agent": BROWSER_UA}, timeout=20, retries=2).decode("utf-8", "replace"),
        flags=re.S)


def _entries(channel):
    """The <entry> blocks of a channel's two feeds. Raises if the main one cannot be read."""
    out = _get("channel_id=" + channel)
    try:
        out += _get("playlist_id=UULF" + channel[2:])
    except Exception:
        pass  # a channel without long videos has no such list
    return out


def collect(prev):
    now = datetime.now(timezone.utc)
    # keeps the group known even before the first video qualifies, so that one is alerted
    cur = {"_watch": {"id": "interviews:watch", "name": "watch", "group": "interviews", "silent": True}}
    errors, read = [], 0

    def fetch(channel):
        try:
            return _entries(channel), None
        except Exception as e:
            return [], str(e)[:60]
    with ThreadPoolExecutor(8) as pool:
        feeds = list(pool.map(fetch, [c for _, c in config.INTERVIEW_CHANNELS]))
    for (label, _), (blocks, error) in zip(config.INTERVIEW_CHANNELS, feeds):
        if error:
            errors.append("%s: %s" % (label, error))
            continue
        read += 1
        for block in blocks:
            title = _text(block, "title")  # descriptions name people in passing: title only
            who = [(n, o) for n, o, rx in config.INTERVIEW_PEOPLE if re.search(rx, title.lower())]
            if not who:
                continue
            vid = _text(block, "yt:videoId")
            m = re.search(r'views="(\d+)"', block)
            views = int(m.group(1)) if m else 0
            try:
                published = datetime.fromisoformat(_text(block, "published").replace("Z", "+00:00"))
            except ValueError:
                continue
            if not vid or views < config.INTERVIEW_MIN_VIEWS or \
                    (now - published).days > config.INTERVIEW_MAX_AGE_DAYS:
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
    for show, playlist, org, who in config.INTERVIEW_SHOWS:
        try:
            blocks = _get("playlist_id=" + playlist)
        except Exception as e:
            errors.append("%s: %s" % (show, str(e)[:60]))
            continue
        for block in blocks:
            vid, m = _text(block, "yt:videoId"), re.search(r'views="(\d+)"', block)
            try:
                published = datetime.fromisoformat(_text(block, "published").replace("Z", "+00:00"))
            except ValueError:
                continue
            if not vid or (now - published).days > config.INTERVIEW_MAX_AGE_DAYS:
                continue
            cur["yt:" + vid] = {
                "id": "interview " + org, "org": org, "group": "interviews", "always": True,
                "name": _text(block, "title"), "url": "https://www.youtube.com/watch?v=" + vid,
                "detail": "%s views · %s · %s" % (_views(int(m.group(1)) if m else 0), show,
                                                  _age(published, now)),
                "title": "Interview · %s" % show, "who": who, "published": published.isoformat(),
            }
    if errors:
        print("  interviews warnings:", "; ".join(errors))
    if not read:
        raise RuntimeError("; ".join(errors) or "no feeds")
    return cur
