"""Optional X recent search. Recheck one day of posts: an earlier post can get hot later.

A new upload is not proof of the original recording date. Only an archived YouTube
link or an actual reference to a dated video post can confirm a resurfacing.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit

from .. import config
from ..util import http_get

SEARCH = "https://api.x.com/2/tweets/search/recent?"
DAY = timedelta(days=1)
AI = re.compile(
    r"\b(ai|agi|artificial intelligence|machine learning|llms?|chat ?gpt|gpt|openai|anthropic|"
    r"claude|deepmind|gemini|grok|xai|deepseek|kimi|qwen|codex|copilot|mistral)\b|人工智能|大模型", re.I)


def _date(s):
    try:
        d = datetime.fromisoformat((s or "").replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _youtube(url):
    try:
        u = urlsplit(url)
    except ValueError:
        return None
    path = u.path.strip("/").split("/")
    if u.hostname == "youtu.be":
        vid = path[0]
    elif u.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
        if path == ["watch"]:
            vid = parse_qs(u.query).get("v", [""])[0]
        elif len(path) >= 2 and path[0] in ("shorts", "embed", "live"):
            vid = path[1]
        else:
            return None
    else:
        return None
    return vid if re.fullmatch(r"[\w-]{11}", vid, re.ASCII) else None


def _hint(text, archive):
    # A complete long title, or a distinctive quote with the same named speaker.
    # Neither is proof; don't even offer a hint if several videos match.
    def words(s):
        return " ".join(re.findall(r"\w+(?:'\w+)?", s.lower().replace("’", "'")))

    body = " " + words(text) + " "
    matches = []
    for vid, item in archive.items():
        title = words(item.get("title", ""))
        phrase = words(item.get("phrase") or "")
        if len(title) >= 45 and title.count(" ") >= 7 and " " + title + " " in body:
            matches.append(vid)
        elif (phrase and " " + phrase + " " in body
              and re.search(r"(?:^| )(?:[a-z]+(?:'[a-z]+)? ){10}", phrase + " ")
              and any(re.search(rx, title) and re.search(rx, text) for _, _, rx in config.INTERVIEW_PEOPLE)):
            matches.append(vid)
    return matches[0] if len(matches) == 1 else None


def _candidate(post, users, refs, videos, now, archive):
    metrics = post.get("public_metrics") or {}
    views, likes = metrics.get("impression_count") or 0, metrics.get("like_count") or 0
    created = _date(post.get("created_at"))
    if not created or not now - DAY <= created <= now or (views < 50000 and likes < 1000):
        return None

    def video(p):
        return any(k in videos for k in p.get("attachments", {}).get("media_keys", []))

    links = post.get("referenced_tweets") or post.get("referenced_posts") or []
    source_ids = [r["id"] for r in links if r["type"] == "quoted"]
    reused = post.get("attachments", {}).get("media_source_tweet_id") or []
    source_ids.extend([reused] if isinstance(reused, str) else reused)
    sources = [refs[i] for i in source_ids if i in refs and i != post["id"]]
    source = next((p for p in sources if video(p)), None)
    texts, ids = [], []
    for p in [post] + sources:
        note = p.get("note_tweet") or p.get("note_post") or {}
        texts.append(note.get("text") or p.get("text", ""))
        for part in (p, note):
            for url in part.get("entities", {}).get("urls", []):
                vid = _youtube(url.get("expanded_url") or url.get("url", ""))
                if vid and vid not in ids:
                    ids.append(vid)
    if not (ids or video(post) or source):
        return None
    vid = ids[0] if len(ids) == 1 else None
    item = archive.get(vid, {})
    text = " ".join(texts + [item.get("title", "")]).lower()
    who = next((name for name, _, rx in config.INTERVIEW_PEOPLE if re.search(rx, text)), "")
    if not who and not AI.search(text):
        return None

    date = _date(item.get("published"))
    key, original = "x:" + post["id"], ""
    if vid:
        key, original = "yt:" + vid, "https://www.youtube.com/watch?v=" + vid
    elif source:
        key, original = "x:" + source["id"], "https://x.com/i/status/" + source["id"]
        date = _date(source.get("created_at"))
    if date:
        if (now - date).days <= config.INTERVIEW_MAX_AGE_DAYS:
            return None
        detail = ("原片发布 " if vid else "原视频帖发布 ") + date.date().isoformat()
    else:
        detail = "热门切片，原日期待核"
        hint = _hint(text, archive) if not ids and not source else None
        if hint:
            matched = _date(archive[hint].get("published"))
            if matched and (now - matched).days <= config.INTERVIEW_MAX_AGE_DAYS:
                return None
            if matched:
                detail = "疑似旧片 · 对应片段 " + matched.date().isoformat()
            original = "https://www.youtube.com/watch?v=" + hint
    user = users.get(post.get("author_id"))
    result = {
        "key": key, "url": "https://x.com/%s/status/%s" % (user or "i", post["id"]),
        "name": ("@%s · " % user if user else "") + (who + " " if who else "") + "AI 视频",
        "detail": "%s · X 曝光 %d · %d 赞" % (detail, views, likes), "old": date is not None,
    }
    if original:
        result["original_url"] = original
    return result


def fetch(token, accounts, now, archive):
    """One bounded request. Missing credentials disable this optional source."""
    authors = ["from:" + u for u in accounts if re.fullmatch(r"[A-Za-z0-9_]{1,15}", u)]
    if not token or not authors:
        return []
    params = {
        "query": "(%s) (has:video_link OR is:quote OR url:youtube.com OR url:youtu.be) -is:retweet"
                 % " OR ".join(authors),
        "start_time": (now - DAY).strftime("%Y-%m-%dT%H:%M:%SZ"), "max_results": 25,
        "tweet.fields": "author_id,created_at,attachments,entities,note_tweet,public_metrics,referenced_tweets",
        "expansions": "author_id,attachments.media_keys,referenced_tweets.id,attachments.media_source_tweet",
        "user.fields": "username", "media.fields": "type",
    }
    for attempt in range(2):
        try:
            data = json.loads(http_get(SEARCH + urlencode(params), {"Authorization": "Bearer " + token},
                                       timeout=15, retries=1))
            break
        except HTTPError as e:
            # Some versions expose post.fields instead of tweet.fields. Never
            # retry a successful (possibly billable) response or a rate limit.
            if e.code == 400 and not attempt:
                del params["tweet.fields"]
                params["post.fields"] = "author_id,created_at,attachments,entities,note_post,public_metrics"
                params["expansions"] = "author_id,attachments.media_keys,referenced_posts,attachments.media_source_tweet"
                continue
            raise RuntimeError("X recent search: HTTP %s" % e.code) from None
        except (OSError, ValueError):
            raise RuntimeError("X recent search: request or response error") from None
    if data.get("errors") and not data.get("data"):
        raise RuntimeError("X recent search: API error")
    inc = data.get("includes", {})
    users = {u["id"]: u["username"] for u in inc.get("users", [])}
    refs = {t["id"]: t for t in inc.get("tweets", []) + inc.get("posts", [])}
    videos = {m["media_key"] for m in inc.get("media", []) if m["type"] == "video"}
    out = {}
    for post in data.get("data", []):
        candidate = _candidate(post, users, refs, videos, now, archive)
        if candidate:
            out.setdefault(candidate["key"], candidate)
    return list(out.values())
