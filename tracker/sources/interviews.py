"""Interviews with Sam Altman, Dario Amodei or Jensen Huang that are taking off on YouTube.

Reads the public RSS feed of each channel in config.INTERVIEW_CHANNELS (the feed
carries the view count), keeps videos whose title names one of
config.INTERVIEW_PEOPLE, and reports a video once it is younger than
config.INTERVIEW_MAX_AGE_DAYS and has at least config.INTERVIEW_MIN_VIEWS views.
"""
import html as htmllib
import re
from datetime import datetime, timezone

from .. import config
from ..util import BROWSER_UA, http_get

NAME = "interviews"
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id="


def _text(block, tag):
    m = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), block, flags=re.S)
    return htmllib.unescape(m.group(1)).strip() if m else ""


def _views(n):
    return "%.1fM" % (n / 1e6) if n >= 1e6 else "%dK" % (n // 1000) if n >= 1000 else str(n)


def _age(published, now):
    h = (now - published).total_seconds() / 3600
    return "%d hours ago" % max(1, h) if h < 48 else "%d days ago" % (h // 24)


def collect(prev):
    now = datetime.now(timezone.utc)
    # keeps the group known even before the first video qualifies, so that one is alerted
    cur = {"_watch": {"id": "interviews:watch", "name": "watch", "group": "interviews", "silent": True}}
    errors, read = [], 0
    for label, channel in config.INTERVIEW_CHANNELS:
        try:
            body = http_get(FEED + channel, {"User-Agent": BROWSER_UA}, timeout=20,
                            retries=2).decode("utf-8", "replace")
        except Exception as e:
            errors.append("%s: %s" % (label, str(e)[:60]))
            continue
        read += 1
        for block in re.findall(r"<entry>.*?</entry>", body, flags=re.S):
            title = _text(block, "title")  # descriptions name people in passing: title only
            who = [p for p, rx in config.INTERVIEW_PEOPLE if re.search(rx, title.lower())]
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
            org = " ".join(who)
            person = " & ".join({"anthropic": "Dario Amodei", "openai": "Sam Altman", "nvidia": "Jensen Huang"}[w] for w in who)
            cur["yt:" + vid] = {
                "id": "interview " + org, "org": org, "group": "interviews", "always": True,
                "name": title, "url": "https://www.youtube.com/watch?v=" + vid,
                "detail": "%s views · %s · %s" % (_views(views), label, _age(published, now)),
                "title": "Interview taking off · %s" % person,
            }
    if errors:
        print("  interviews warnings:", "; ".join(errors))
    if not read:
        raise RuntimeError("; ".join(errors) or "no feeds")
    return cur
