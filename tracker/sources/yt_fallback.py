"""Public YouTube pages, only when RSS fails. No account, API key or media downloads."""
import html
import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import config
from ..util import BROWSER_UA


def _page(path):
    # A last resort: one bounded request per page, no extra retries on rate limits.
    req = urllib.request.Request("https://www.youtube.com/" + path, headers={
        "User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=6) as response:
        return response.read(5 * 1024 * 1024).decode("utf-8", "replace")


def _data(page, key):
    match = re.search(r"\b" + key + r"\s*=\s*", page)
    if match:
        obj, _ = json.JSONDecoder().raw_decode(page, match.end())
        if isinstance(obj, dict):
            return obj
    return {}


def _nodes(obj, names):
    if isinstance(obj, list):
        for item in obj:
            yield from _nodes(item, names)
    elif isinstance(obj, dict):
        for key, value in obj.items():
            if key in names and isinstance(value, dict):
                yield value
            elif isinstance(value, (dict, list)):
                yield from _nodes(value, names)


def _date(value):
    # Preserve exact offsets where available. Day-only labels use the start
    # of YouTube's Pacific calendar day, never "now minus 3d" or another guess.
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        dt = datetime.strptime(value, "%b %d, %Y")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("America/Los_Angeles"))
    return dt.isoformat()


def _label(obj):
    return obj.get("content") or obj.get("simpleText") or "".join(
        part.get("text", "") for part in obj.get("runs", []))


def watch_info(vid):
    """Return metadata for this video only, never a related video's figures."""
    if not re.fullmatch(r"[\w-]{11}", vid, re.ASCII):
        raise ValueError("invalid YouTube ID")
    page = _page("watch?v=" + vid + "&hl=en")
    player = _data(page, "ytInitialPlayerResponse")
    details = player.get("videoDetails", {})
    micro = player.get("microformat", {}).get("playerMicroformatRenderer", {})
    if details.get("videoId", vid) != vid or micro.get("externalVideoId", vid) != vid:
        raise ValueError("wrong YouTube video")
    title = details.get("title", "")
    date = micro.get("publishDate")
    count = micro.get("viewCount") or details.get("viewCount")
    if not date or not count or not title:
        data = _data(page, "ytInitialData")
        if data.get("currentVideoEndpoint", {}).get("watchEndpoint", {}).get("videoId", vid) != vid:
            raise ValueError("wrong YouTube video")
        header = next(_nodes(data, {"videoDescriptionHeaderRenderer"}), {})
        primary = next(_nodes(data, {"videoPrimaryInfoRenderer"}), {})
        title = title or _label(primary.get("title", {}))
        date = date or (header.get("publishDate") or primary.get("dateText") or {}).get("simpleText")
        counter = primary.get("viewCount", {}).get("videoViewCountRenderer", {})
        count = (count or counter.get("originalViewCount") or header.get("views", {}).get("simpleText")
                 or counter.get("viewCount", {}).get("simpleText"))
    if not title:
        match = re.search(r'<meta property="og:title" content="([^"]+)"', page)
        title = html.unescape(match.group(1)) if match else ""
    views = re.fullmatch(r"(\d+|\d{1,3}(?:,\d{3})+)(?: views?)?", str(count))
    if not date or not views:
        raise ValueError("missing publication date or exact view count")
    return {"title": title, "published": _date(date), "views": int(views[1].replace(",", ""))}


def _candidates(channel, tab):
    data = _data(_page("channel/" + channel + "/" + tab + "?hl=en"), "ytInitialData")
    cards = _nodes(data.get("contents"), {"lockupViewModel", "shortsLockupViewModel",
                                          "videoRenderer", "reelItemRenderer"})
    found = False
    matches = {}
    for card in cards:
        short_id = card.get("entityId", "").removeprefix("shorts-shelf-item-")
        vid = card.get("contentId") or card.get("videoId") or short_id
        meta = card.get("metadata", {}).get("lockupMetadataViewModel", {})
        label = (meta.get("title") or card.get("overlayMetadata", {}).get("primaryText")
                 or card.get("title") or card.get("headline") or {})
        title = _label(label)
        if title and re.fullmatch(r"[\w-]{11}", vid, re.ASCII):
            found = True
            if any(re.search(rx, title.lower()) for _, _, rx in config.INTERVIEW_PEOPLE):
                matches[vid] = title
    if not found:
        raise ValueError("YouTube " + tab + " page empty or changed")
    return matches


def channel_entries(channel):
    """Try both tabs. Inspect at most two matching videos, preferring one of each."""
    if not re.fullmatch(r"UC[\w-]{22}", channel, re.ASCII):
        raise ValueError("invalid YouTube channel")
    tabs, errors = [], []
    for tab in ("videos", "shorts"):
        try:
            tabs.append(list(_candidates(channel, tab).items()))
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                raise
            errors.append(exc)
    if not tabs:
        raise errors[0]
    picks = {}
    for i in (0, 1):
        for items in tabs:
            if len(items) > i:
                picks.update([items[i]])
    return _details(picks)


def _details(picks):
    out, errors = [], []
    for vid, title in list(picks.items())[:2]:
        try:
            info = watch_info(vid)
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            errors.append(exc)
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                break
            continue
        out.append(dict(info, vid=vid, title=info.get("title") or title))
    if picks and not out:
        raise errors[-1]
    return out


def _priority(labels):
    # Only rank requests. A rounded label never becomes the publication date.
    for label in labels:
        age = re.search(r"\b(\d+)\s*(s|seconds?|m|min(?:utes?)?|h|hours?|d|days?|"
                        r"w|weeks?|mo|months?|y|years?) ago\b", label, re.I)
        if age:
            unit = age[2].lower()
            hours = {"s": 1/3600, "m": 1/60, "h": 1, "d": 24, "w": 168, "y": 8760}
            return int(age[1]) * (720 if unit.startswith("mo") else hours[unit[0]])
    return None


def playlist_entries(playlist):
    """Check recent episodes of a whole show, excluding unrelated recommendations."""
    if not re.fullmatch(r"[\w-]{10,80}", playlist, re.ASCII):
        raise ValueError("invalid YouTube playlist")
    data = _data(_page("playlist?list=" + playlist + "&hl=en"), "ytInitialData")
    # Keep the extra boundary day; the caller filters using the actual watch date.
    boundary = 24 * (config.INTERVIEW_MAX_AGE_DAYS + 1)
    candidates = {}
    for card in _nodes(data.get("contents"), {"lockupViewModel", "playlistVideoRenderer"}):
        vid = card.get("contentId") or card.get("videoId") or ""
        context = card.get("rendererContext") or card.get("navigationEndpoint")
        if not re.fullmatch(r"[\w-]{11}", vid, re.ASCII) or not any(
                ep.get("playlistId") == playlist and ep.get("videoId") == vid
                for ep in _nodes(context, {"watchEndpoint"})):
            continue
        meta = card.get("metadata", {}).get("lockupMetadataViewModel", {})
        title = _label(meta.get("title") or card.get("title") or {})
        labels = [_label(t) for t in _nodes(meta.get("metadata"), {"text"})]
        labels.append(_label(card.get("videoInfo", {})))
        candidates[vid] = (_priority(labels), title)
    if not candidates:
        raise ValueError("YouTube playlist empty, mismatched or changed")
    ranked = sorted(candidates.items(), key=lambda item: (item[1][0] is None, item[1][0]))
    return _details({vid: title for vid, (age, title) in ranked if age is None or age <= boundary})
