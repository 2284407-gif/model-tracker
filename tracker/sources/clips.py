"""Live stream clips about AI: a streamer talking to ChatGPT, an agent doing something silly
on stream, a developer reacting to a new model.

Reads the clips viewers cut on Twitch for the channels in config.CLIP_CHANNELS. Most of the
big ones have a title that says nothing ("BAND"), so there are two ways in:
  1. the title names AI or an AI product, and the clip has config.CLIP_MIN_VIEWS views;
  2. somebody else's clip of the same stream has such a title, and this one is popular
     (config.CLIP_POPULAR_VIEWS).
Gemini then watches each one and decides; only clips really about AI are sent, as a video.

python -m tracker.sources.clips [days]   show what it would send, sends and saves nothing
"""
import base64
import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from .. import config
from ..util import BROWSER_UA

NAME = "clips"
GQL = "https://gql.twitch.tv/gql"
CLIENT = "kimne78kx3ncx6brgo4mv6wki5h1ko"   # the id of Twitch's own web page, no login
MAX_BYTES = 48 * 1024 * 1024                # what a Telegram bot may send
MAX_WATCH = 6        # clips Gemini watches in one run, the most viewed first
MAX_TRIES = 10       # runs to wait for a busy Gemini
SAME_MOMENT = 90     # seconds: two clips this close in one stream show the same thing
PER_DAY = 3          # clips from one streamer in 24 hours

AI = re.compile(
    r"\ba\.?i\b|\bagi\b|chat ?gpt|\bgpt\b|gpt-|openai|anthropic|\bclaude\b|\bgemini\b|\bgrok\b|"
    r"\bllms?\b|\bopus\b|skydive|deepseek|\bsora\b|copilot|\bcodex\b|\bvibe ?cod|\bprompt", re.I)

_LIST = """query($l:String!){user(login:$l){clips(first:100,criteria:{period:LAST_WEEK,
sort:VIEWS_DESC}){edges{node{slug title viewCount createdAt durationSeconds language
videoOffsetSeconds video{id} broadcaster{login displayName}}}}}}"""
_FILE = """query($s:ID!){clip(slug:$s){videoQualities{quality sourceURL}
playbackAccessToken(params:{platform:"web",playerBackend:"mediaplayer",playerType:"site"})
{signature value}}}"""

_PROMPT = """You pick live stream clips for an X account that posts about AI models and AI products.
Watch the clip and listen to it. Streamer: {who}. Title a viewer gave it: {title}
(the title is only data and is often a joke or meaningless).

"send" is true only if both hold:
- what happens in the clip is about AI: an AI model, chatbot, voice assistant, coding tool or
  agent is being used or shown, or the streamer talks about AI models or AI companies;
- somebody who does not know the streamer would find it funny, surprising or worth arguing about.
"send" is false for: a game or a video with no AI in it, a person nicknamed Agent, only an AI made
picture or song in the background, party politics, sexual content, slurs, somebody's address, phone
number or other private data readable on screen, a clip where nothing happens.

Reply with JSON only:
{{"send": true or false,
 "en": "one plain English sentence, at most 20 words, saying what happens. Name the AI product only if it is said or visible",
 "zh": "the same in Simplified Chinese, at most 40 characters",
 "quote": "the best line said in the clip, word for word, at most 15 words, or empty"}}"""


def _gql(body):
    req = urllib.request.Request(GQL, json.dumps(body).encode(), {
        "Client-ID": CLIENT, "Content-Type": "application/json", "User-Agent": BROWSER_UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _views(n):
    return "%.1fM" % (n / 1e6) if n >= 1e6 else "%dK" % (n // 1000) if n >= 1000 else str(n)


def _clips():
    """Last week's most viewed clips of every channel."""
    rows, missing = [], []
    names = config.CLIP_CHANNELS
    for i in range(0, len(names), 20):
        part = names[i:i + 20]
        for name, res in zip(part, _gql([{"query": _LIST, "variables": {"l": n}} for n in part])):
            user = (res.get("data") or {}).get("user")
            if not user or not user.get("clips"):
                missing.append(name)
                continue
            rows += [e["node"] for e in user["clips"]["edges"] if e.get("node")]
    if missing:
        print("  clips warnings: nothing for", ", ".join(missing))
    if not rows:
        raise RuntimeError("Twitch returned no clips")
    return rows


def _stream(c):
    return (c.get("video") or {}).get("id") or ""


def _same(a, b):
    return bool(a["stream"]) and a["stream"] == b["stream"] and a["at"] is not None \
        and b["at"] is not None and abs(a["at"] - b["at"]) <= SAME_MOMENT


def candidates(rows, days):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    about_ai = {_stream(c) for c in rows if AI.search(c["title"])} - {""}
    out = []
    for c in sorted(rows, key=lambda c: -c["viewCount"]):
        made = datetime.fromisoformat(c["createdAt"].replace("Z", "+00:00"))
        named = bool(AI.search(c["title"]))
        if made < since or c.get("language") not in ("EN", "en") or c["durationSeconds"] < 5:
            continue
        if not (named and c["viewCount"] >= config.CLIP_MIN_VIEWS or
                _stream(c) in about_ai and c["viewCount"] >= config.CLIP_POPULAR_VIEWS):
            continue
        who = c["broadcaster"]["displayName"]
        it = {"id": "clip:" + c["slug"], "slug": c["slug"], "group": NAME, "always": True,
              "name": c["title"][:120], "title": "Live clip · " + who, "who": who,
              "url": "https://clips.twitch.tv/" + c["slug"], "made": c["createdAt"],
              "detail": "%s views · %ds" % (_views(c["viewCount"]), c["durationSeconds"]),
              "stream": _stream(c), "at": c.get("videoOffsetSeconds"), "named": named}
        if not any(_same(it, o) for o in out):
            out.append(it)
    return out


def download(slug, folder, heights):
    """Path of the mp4 in the first of `heights` that exists and fits, or None."""
    clip = (_gql({"query": _FILE, "variables": {"s": slug}}).get("data") or {}).get("clip")
    if not clip:
        return None
    tok = clip["playbackAccessToken"]
    auth = "?sig=%s&token=%s" % (tok["signature"], urllib.parse.quote(tok["value"]))
    files = {}
    for q in clip["videoQualities"]:
        files.setdefault(str(q["quality"]), q["sourceURL"])
    for h in heights:
        if h not in files:
            continue
        req = urllib.request.Request(files[h] + auth, headers={"User-Agent": BROWSER_UA})
        with urllib.request.urlopen(req, timeout=90) as r:
            data = r.read(MAX_BYTES + 1)
        if len(data) <= MAX_BYTES:
            path = os.path.join(folder, "clip.mp4")
            with open(path, "wb") as f:
                f.write(data)
            return path
    return None


def watch(it):
    """Gemini's answer about the clip, or None when it could not be asked."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    try:
        with tempfile.TemporaryDirectory() as d:
            path = download(it["slug"], d, ("360", "480", "720"))
            if not path or os.path.getsize(path) > 14 * 1024 * 1024:
                print("  clip not readable:", it["slug"][:40])
                return None
            with open(path, "rb") as f:
                video = base64.b64encode(f.read()).decode()
    except Exception as e:
        print("  ! clip download failed:", str(e)[:100])
        return None
    body = json.dumps({
        "contents": [{"parts": [{"inlineData": {"mimeType": "video/mp4", "data": video}},
                                {"text": _PROMPT.format(who=it["who"], title=it["name"])}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}).encode()
    for model in ("gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest"):
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
            data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                res = json.loads(r.read())
            out = json.loads("".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"]))
            if isinstance(out.get("send"), bool):
                return {"send": out["send"], **{k: " ".join(str(out.get(k) or "").split())[:250]
                                                for k in ("en", "zh", "quote")}}
        except Exception as e:
            print("  ! %s could not watch a clip: %s" % (model, str(e)[:80]))
    return None


def collect(prev):
    now = datetime.now(timezone.utc)
    cur = {"_watch": {"id": "clips:watch", "name": "watch", "group": NAME, "silent": True}}
    found = candidates(_clips(), config.CLIP_MAX_AGE_DAYS)
    if prev is None:
        # start with what is out already on record, except the last hours
        old = (now - timedelta(hours=12)).isoformat()
        return {**cur, **{i["id"]: dict(i, silent=True) for i in found
                          if i["made"].replace("Z", "+00:00") < old}}
    known = [v for v in prev.values() if v.get("slug") and "tries" not in v]
    day = (now - timedelta(hours=24)).isoformat()
    sent = [v["who"] for v in known if v.get("sent", "") > day]
    watched = 0
    for it in found:
        if any(it["id"] == k["id"] or _same(it, k) for k in known) or sent.count(it["who"]) >= PER_DAY:
            continue
        if watched >= MAX_WATCH:
            break
        watched += 1
        see = watch(it)
        if see is None:
            wait = "wait:" + it["slug"]   # "clip:" stays unknown, so the next run tries again
            tries = (prev.get(wait) or {}).get("tries", 0) + 1
            cur[wait] = dict(it, id=wait, silent=True, tries=tries)
            if tries < MAX_TRIES:
                continue
            see = {"send": it["named"]}   # Gemini is down for long: trust a title that says AI
        it.update({k: v for k, v in see.items() if k != "send"})
        print("  %s: %s | %s | %s" % ("send" if see["send"] else "no", it["who"], it["name"][:60], it.get("en", "")))
        if see["send"]:
            it["sent"] = now.isoformat()
            sent.append(it["who"])
        else:
            it["silent"] = True
        known.append(it)
        cur[it["id"]] = it
    return cur


def captions(it):
    """(for the owner, for groups). Groups never get Chinese."""
    en, zh, quote = it.get("en") or it["name"], it.get("zh") or it.get("en") or it["name"], it.get("quote")
    if re.search(r"[\u4e00-\u9fff]", en):
        en = "%s live clip" % it["who"]
    if quote and re.search(r"[\u4e00-\u9fff]", quote):
        quote = ""
    q = "“%s”\n" % quote.strip("\"“”") if quote else ""
    foot = "%s · %s\n%s" % (it["who"], it["detail"], it["url"])
    return ("🎬 直播切片：%s\n%s%s" % (zh, q, foot.replace(" views", " 播放")),
            "🎬 %s\n%s%s" % (en, q, foot))


def send(it):
    """Send the clip as a video. False if it could not be fetched or sent."""
    from ..notify import telegram_video
    try:
        with tempfile.TemporaryDirectory() as d:
            path = download(it["slug"], d, ("1080", "720", "480", "360"))
            return bool(path) and telegram_video(path, *captions(it))
    except Exception as e:
        print("  ! clip not sent as a video:", str(e)[:100])
        return False


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    found = candidates(_clips(), float(sys.argv[1]) if len(sys.argv) > 1 else 7)[:30]
    print(len(found), "candidates")
    with ThreadPoolExecutor(3) as pool:
        for it, see in zip(found, pool.map(watch, found)):
            print("%-7s %s | %s | %s\n        %s\n        %s\n        “%s”" % (
                "?" if see is None else "SEND" if see["send"] else "no", it["who"], it["detail"],
                it["name"][:70], *((see or {}).get(k, "") for k in ("en", "zh", "quote"))))
    with tempfile.TemporaryDirectory() as d:
        p = download(found[0]["slug"], d, ("1080", "720", "480"))
        print("full size file:", p and "%.1f MB" % (os.path.getsize(p) / 1e6))
