"""Runs on Anika's own computer (YouTube refuses downloads from cloud servers).

Every run: finds Altman / Amodei / Jensen Huang interviews taking off on YouTube (same channels
and rules as the `interviews` source), and for each new one cuts the best
~1 minute, burns English captions into it and sends it to Telegram. A second look scores every
candidate first. Nothing is dropped in silence: when no cut is good enough, the owner gets a
text with the candidates, what is wrong with them and links to the moments.

    python -m tracker.clipper                    check the channels (run every 10 minutes)
    python -m tracker.clipper URL                clip one video now, whatever its views
    python -m tracker.clipper URL 11:21-12:10    cut exactly this part, no questions asked

Settings come from clipper.env next to this repository's README (never committed):
    TELEGRAM_BOT_TOKEN=...
    TELEGRAM_CHAT_ID=...
    GEMINI_API_KEY=...        (free tier, picks the minute)
All qualifying interviews in the shared publication window are eligible from the first check.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "state", "clipper.json")
FONTS = os.path.join(ROOT, "fonts")
MIN_CLIP, MAX_CLIP = 30, 75   # a finished half minute beats one padded to 45 s
MIN_SCORE = 8       # of 10, from the second look; below it the owner gets a text, not a video
MIN_GUEST = 70      # percent of the words that must be the guest's, not the host's
TELL_AFTER = 3      # failed tries before the owner hears that a video is stuck


class Busy(Exception):
    """This video cannot be judged or cut right now. The text says why, in Chinese, for the owner."""


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def load_env():
    p = os.path.join(ROOT, "clipper.env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8-sig"):
            k, _, v = line.strip().partition("=")
            if k and v and not k.startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def cookies_file():
    """A YouTube cookies.txt dropped in the repository folder (any name with 'cookies')."""
    import glob
    found = sorted(glob.glob(os.path.join(ROOT, "*cookies*.txt")), key=os.path.getmtime)
    return found[-1] if found else None


# ---------- captions ----------

def _caption_track(info):
    """Human English captions first, then YouTube's auto captions of the ORIGINAL audio (en-orig).
    Plain auto "en" is often a machine translation of another track (it turned "an agent driven
    attack" into "client-led attack"), so it is only used when the video itself is in English."""
    def json3(tracks):
        for t in tracks or []:
            if t.get("ext") == "json3":
                return t["url"]
    manual, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}
    for lang in ("en", "en-US", "en-GB"):
        if json3(manual.get(lang)):
            return json3(manual[lang])
    if json3(auto.get("en-orig")):
        return json3(auto["en-orig"])
    if (info.get("language") or "en").lower().startswith("en") and not any(k.endswith("-orig") for k in auto):
        return json3(auto.get("en"))
    return None


def words_of(ydl, info):
    """[(start_seconds, word)] from the video's English captions, or []."""
    url = _caption_track(info)
    if not url:
        return []
    return parse_json3(json.loads(ydl.urlopen(url).read().decode("utf-8")))


def _norm(w):
    return re.sub(r"[^\w']", "", w.lower())


def parse_json3(data):
    out = []
    for ev in data.get("events", []):
        t0 = ev.get("tStartMs", 0) / 1000
        dur = ev.get("dDurationMs", 0) / 1000
        segs = [s for s in ev.get("segs") or [] if (s.get("utf8") or "").strip()]
        words = []
        for n, s in enumerate(segs):
            ws = s["utf8"].replace("\n", " ").split()
            a = t0 + s.get("tOffsetMs", 0) / 1000
            nxt = segs[n + 1].get("tOffsetMs") if n + 1 < len(segs) else None
            b = t0 + nxt / 1000 if nxt is not None else max(a + 0.3 * len(ws), t0 + dur)
            if len(segs) == 1 and dur:  # a whole line in one piece: spread it over the line
                b = t0 + dur
            step = (b - a) / max(1, len(ws))
            words += [(a + i * step, w) for i, w in enumerate(ws)]
        if not words:
            continue
        # roll-up captions repeat the end of the previous line: drop that overlap
        tail = [_norm(w) for _, w in out[-30:]]
        head = [_norm(w) for _, w in words]
        for k in range(min(len(tail), len(head)), 0, -1):
            if tail[-k:] == head[:k]:
                words = words[k:]
                break
        out += words
    # keep spoken order (re-sorting by time shuffled ">> Yeah. >> Does Sam call you?" into
    # "Does Sam Yeah"): only make the times non-decreasing
    for i in range(1, len(out)):
        if out[i][0] < out[i - 1][0]:
            out[i] = (out[i - 1][0], out[i][1])
    return out


def transcript(words):
    """'[mm:ss] text' lines, about one every 8 seconds, for the model to read."""
    lines, cur, start = [], [], None
    for t, w in words:
        if start is None:
            start = t
        cur.append(w)
        if t - start >= 8 and w[-1:] in ".?!," or t - start >= 14:
            lines.append("[%d:%02d] %s" % (start // 60, start % 60, " ".join(cur)))
            cur, start = [], None
    if cur:
        lines.append("[%d:%02d] %s" % (start // 60, start % 60, " ".join(cur)))
    return "\n".join(lines)


# ---------- choosing the minute ----------

_PROMPT = """You cut highlight clips for an X (Twitter) account about AI. Below is part of the
transcript of "{title}" ({minutes} minutes), with [m:ss] timestamps. The opening teaser is left out.
">>" marks a change of speaker where the captions have it; otherwise work out from the words who is
talking: the host asks, sets up and reacts, the guest answers.

Find the {n} most exciting moments of the whole conversation, best first: the parts people would
replay and share. Something surprising, bold, funny, emotional or revealing said by {who}: a striking
prediction, a number nobody expected, a sharp jab, a confession, a strong opinion people will argue
about. Pick {lo} to {hi} seconds around each. They must not overlap.

The guest must be the one talking. A host's long question is never a highlight, however interesting
it sounds: take the answer to it.

Cut tight. Start right where that moment begins, not on background, setup, the host's question,
"so", "and", "you know", or a long lead-in. End right after the punchline lands; no wind-down,
no "anyway", no summing up, and never on a question nobody answered. A viewer who sees only this
clip must get it and feel something. Skip stretches that only explain, define, list or wander from
point to point, even if they are on topic.

Transcript:
{text}"""

_REPLY = (
    "\n\nReply with JSON only:\n"
    "{\"clips\": [{\"start\": seconds, \"end\": seconds,\n"
    " \"first_words\": \"the first 8 words of the clip, copied exactly from the transcript\",\n"
    " \"last_words\": \"the last 8 words of the clip, copied exactly from the transcript\",\n"
    " \"quote\": \"the key sentence of the highlight, copied exactly from the transcript; it must be inside the clip\",\n"
    " \"why_zh\": \"one short sentence in Simplified Chinese: what the highlight is and why people will share it\"}]}")

_REVIEW = """You are the last check before video clips go out on an X account about AI. Be strict: a dull
or badly cut clip costs followers. The clips come from "{title}", the guest is {who}. Each one is
given as the words spoken in it, with the words before and after it for context only.

For each clip:
"guest_share": percent of the words INSIDE the clip spoken by the guest and not by the host,
  interviewer, news anchor or narrator. A long thoughtful question is the host talking.
"hook": true if the first sentence already makes a stranger want to hear the next one; false for
  background, setup, a greeting, or a sentence that needs what came before it.
"complete": true if the thought is finished and every question asked in it is answered in it.
"content": 1 to 10, how good the moment itself is, even if it is cut badly.
"score": 1 to 10, the clip exactly as it is cut now. 9 = people will send it to a friend;
  8 = a clear strong moment; 6 = on topic but flat; 4 = explaining, listing, rambling.
"problem_zh": what is wrong with it, in Simplified Chinese, at most 25 characters, or "".
"first_words", "last_words": if a better cut would fix it, the first 8 and the last 8 words of that
  better cut, copied exactly from the text shown (before, clip or after); otherwise "".

{clips}

Reply with JSON only:
{{"clips": [{{"n": 1, "guest_share": 0 to 100, "hook": true or false, "complete": true or false,
 "content": 1 to 10, "score": 1 to 10, "problem_zh": "", "first_words": "", "last_words": ""}}]}}"""

# the small "lite" model is left out: it picks filler. With both busy the video waits for a later run
_MODELS = ("gemini-flash-latest", "gemini-2.5-flash")
TEASER = 120   # seconds at the start of a long video that are usually a montage of highlights


def _find(words, phrase, after=0.0, before=None, last=False):
    """Time of the first (or, with last, the final) word of `phrase` in the captions, or None."""
    q = [_norm(w) for w in (phrase or "").split()]
    q = [w for w in q if w]
    if len(q) < 3:
        return None
    toks = [_norm(w) for _, w in words]
    best, at = 0, None
    for i in range(len(words)):
        t = words[i][0]
        if t < after or (before is not None and t > before):
            continue
        score = sum(1 for j, w in enumerate(q) if i + j < len(toks) and toks[i + j] == w)
        if score > best:
            best, at = score, i
    if at is None or best < max(3, int(len(q) * 0.6)):
        return None
    return words[min(at + len(q) - 1, len(words) - 1)][0] if last else words[at][0]


CONNECTORS = {"and", "but", "which", "because", "or", "also", "and,", "but,"}


def _ends_sentence(words, i):
    """True if word i closes a sentence: end punctuation, a clear pause, or a speaker change next."""
    t, w = words[i]
    nxt_t, nxt_w = words[i + 1] if i + 1 < len(words) else (t + 2, "")
    return (w.rstrip('"\u201d)').endswith((".", "?", "!")) or nxt_t - t >= 0.9
            or nxt_w.startswith(">>"))


def snap_start(words, start, end):
    """Start on the first word of a sentence. If that sentence opens with a connector
    ("And so I looked at it"), take in the sentence before it too, so the clip does not
    begin on a reference to something cut off. Never more than 8 s earlier, never past MAX_CLIP."""
    idx = [i for i, (t, _) in enumerate(words) if t >= start - 0.15]
    if not idx:
        return start
    i = idx[0]
    floor = max(start - 8, end - MAX_CLIP)

    def sentence_start(j):
        while j > 0 and not _ends_sentence(words, j - 1) and words[j - 1][0] >= floor:
            j -= 1
        return j

    i = sentence_start(i)
    first = words[i][1].lstrip(">").strip().lower().strip(",")
    prev = words[i - 1][1] if i > 0 else ""
    # back up over "And ..." only into the speaker's own sentence, never into a question
    # (usually the host's) or across a speaker change
    if first in CONNECTORS and i > 0 and words[i - 1][0] >= floor \
            and not prev.rstrip('"\u201d)').endswith("?") and not words[i][1].startswith(">>"):
        i = sentence_start(i - 1)
    if words[i][0] < floor:
        return start
    j = i   # opening sentence is a question and the answer follows within 8 s: start on the answer
    while j + 1 < len(words) and words[j][0] - words[i][0] <= 8 and not _ends_sentence(words, j):
        j += 1
    if words[j][1].rstrip('"\u201d)').endswith("?") and j + 1 < len(words) \
            and words[j + 1][0] - words[i][0] <= 9:
        i = j + 1
    lead = 0.3
    if i > 0 and words[i][0] - words[i - 1][0] < 0.8:
        lead = 0.05   # the previous word (often the end of the host's question) is right before
    return max(0.0, words[i][0] - lead)


def snap_end(words, start, end):
    """Move `end` to just after the last finished sentence (or clear pause) before it, so the
    clip never stops halfway through a sentence ("Which is what this"). If none is found
    late enough, the first one after it, up to MAX_CLIP."""
    idx = [i for i, (t, _) in enumerate(words) if t >= start]
    # captions mark a new speaker with ">>": once the host cuts in, the clip is over
    for i in idx:
        if words[i][0] >= start + 20 and i + 1 < len(words) and words[i + 1][1].startswith(">>"):
            end = min(end, words[i + 1][0] - 0.05)
            break
    def done(i):
        return _ends_sentence(words, i)
    def cut_after(i):
        t = words[i][0]
        nxt = words[i + 1][0] if i + 1 < len(words) else t + 2
        return min(nxt - 0.05, t + 1.2)
    def full_stop(i):   # a real sentence end; a pause or the host cutting in can be mid-sentence
        return words[i][1].rstrip('"\u201d)').endswith((".", "?", "!"))
    for ok in (full_stop, done):   # captions without punctuation fall back to pauses
        before = [i for i in idx if start + MIN_CLIP <= words[i][0] <= end - 1.0 and ok(i)]
        if before:
            return cut_after(before[-1])
        after = [i for i in idx if end - 1.0 < words[i][0] <= start + MAX_CLIP and ok(i)]
        if after:
            return cut_after(after[0])
    return end


FILLERS = {"uh", "um", "uhm", "erm", "mm", "hmm"}
ANSWER_WORDS = 12   # an answer shorter than this ("Yeah. I agree.") is not one yet
LONG_TURN = 45      # words; a longer turn is a monologue: keep only its first sentence
MAX_WITH_ANSWER = MAX_CLIP + 45   # a clip may run this long when it would otherwise end on a question


def _turns(words, a, b):
    """[(first_index, last_index)] speaker turns (split at ">>") between word indexes a..b."""
    out, i0 = [], a
    for i in range(a, b + 1):
        if i > i0 and words[i][1].startswith(">>"):
            out.append((i0, i - 1))
            i0 = i
    out.append((i0, b))
    return out


def ends_on_question(words, start, end):
    """True if the last words of the clip are a question."""
    said = [w for t, w in words if start <= t < end and _norm(w)]
    return bool(said) and said[-1].rstrip('"\u201d)').endswith("?")


def finish_exchange(words, start, end, limit=MAX_WITH_ANSWER):
    """If the clip stops on a question (or right where the host cuts in with one), carry on
    through the answer: short back-and-forth turns are kept whole, a long monologue only up to
    its first full sentence. Never past start + limit."""
    idx = [i for i, (t, _) in enumerate(words) if start <= t < end]
    if not idx:
        return end
    j = idx[-1]
    def full_stop(i):
        return words[i][1].rstrip('"\u201d)').endswith((".", "?", "!"))
    def asks(i0, i1):
        return any(words[k][1].rstrip('"\u201d)').endswith("?") for k in range(i0, i1 + 1))
    # is a question pending? the last turn in the clip asks one, or the next turn does
    last_turn = _turns(words, idx[0], j)[-1]
    k = j + 1
    nxt = None
    if k < len(words) and words[k][1].startswith(">>"):
        n1 = k
        while n1 + 1 < len(words) and not words[n1 + 1][1].startswith(">>"):
            n1 += 1
        nxt = (k, n1)
    # or the very last words are a question: a clip that is all one host's monologue, or captions
    # without ">>", show no turn to look at
    pending = (last_turn[0] > idx[0] and asks(*last_turn)) or (nxt and asks(*nxt)) \
        or ends_on_question(words, start, end)
    if not pending:
        return end
    if nxt and asks(*nxt):
        j = nxt[1]
    first = True
    while j + 1 < len(words):
        k0 = j + 1
        k1 = k0
        while k1 + 1 < len(words) and not words[k1 + 1][1].startswith(">>"):
            k1 += 1
        n = sum(1 for k in range(k0, k1 + 1) if _norm(words[k][1]) not in FILLERS and _norm(words[k][1]))
        if n > LONG_TURN:
            e = k0
            need = ANSWER_WORDS if first else 0
            while e < k1 and (not full_stop(e) or asks(e, e) or e - k0 + 1 < need):
                e += 1
            if words[e][0] - start <= limit:
                j = e
            break
        if words[k1][0] - start > limit:
            break
        j, first = k1, False
        if not asks(k0, k1) and j + 1 < len(words) and words[j + 1][0] - words[j][0] > 1.5:
            break   # the answer is done and nobody follows up
    t = words[j][0]
    nxt_t = words[j + 1][0] if j + 1 < len(words) else t + 2
    return max(end, min(nxt_t - 0.05, t + 1.2))


def _ask(prompt):
    """Gemini's JSON answer (free tier). Raises Busy when no good model answers now."""
    import urllib.request
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise Busy("clipper.env 里没有 GEMINI_API_KEY")
    for model in _MODELS:
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                res = json.loads(r.read())
            text = "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"])
            out = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
            if isinstance(out.get("clips"), list):
                return [c for c in out["clips"] if isinstance(c, dict)]
            raise ValueError("no clips in the answer")
        except Exception as e:
            why = ""
            if hasattr(e, "read"):
                try:
                    why = json.loads(e.read()).get("error", {}).get("message", "")
                except Exception:
                    pass
            log("  %s failed: %s %s" % (model, str(e)[:80], why[:160]))
    raise Busy("Gemini 正忙或额度用完，还没法挑选")


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _bounds(words, pick, duration, skip):
    """Turn one of the model's picks into a cut on whole sentences. None if its quote is not in the
    captions. "start"/"end" are always set, and "bad" says so when no clean cut holds the quote."""
    # the model's seconds are often off, and its words can point elsewhere: the clip must
    # contain the quote we show in the message, found in the captions
    q0 = _find(words, pick.get("quote"), after=skip)
    q1 = _find(words, pick.get("quote"), after=skip, last=True)
    if q0 is None or q1 is None or q1 < q0:
        log("  quote not found in the captions, not trusted")
        return None
    s2 = _find(words, pick.get("first_words"), after=max(skip, q1 - MAX_CLIP), before=q0 + 0.5)
    start = s2 - 0.3 if s2 is not None and s2 >= q0 - 30 else max(skip, q0 - 12)   # short lead-in
    e2 = _find(words, pick.get("last_words"), after=q1 - 0.5, before=start + MAX_CLIP + 15, last=True)
    end = e2 + 1.0 if e2 is not None else q1 + 3
    if end - start > MAX_CLIP:   # keep the quote, drop lead-in first
        start = max(start, min(q0 - 3, end - MAX_CLIP))
    start = max(float(skip), min(start, duration - MIN_CLIP))
    if not start + MIN_CLIP <= end <= start + MAX_CLIP:   # never a 20 s scrap
        end = min(duration, max(end, start + MIN_CLIP), start + MAX_CLIP)
    start = snap_start(words, start, min(end, duration))
    end = snap_end(words, start, min(end, duration))
    end = min(end, start + MAX_CLIP, duration)
    end = min(finish_exchange(words, start, end), duration)   # never stop on an unanswered question
    out = dict(pick, start=start, end=end)
    if end - start < MIN_CLIP - 1 or start > q0 + 0.5 or end < q1:
        out["bad"] = "这一段剪不完整"
    log("  quote at %.1f-%.1f, cut %.1f-%.1f %s" % (q0, q1, start, end, out.get("bad", "")))
    return out


def candidates(title, duration, words, who, n=5):
    """Up to n different moments picked by Gemini, each cut on whole sentences. Raises Busy."""
    skip = TEASER if duration > 600 else 0
    body_words = [(t, w) for t, w in words if t >= skip] or words
    prompt = _PROMPT.format(title=title, minutes=int(duration // 60), lo=MIN_CLIP, n=n,
                            hi=MAX_CLIP - 10, who=who, text=transcript(body_words)) + _REPLY
    found = []
    for pick in _ask(prompt)[:n]:
        c = _bounds(words, pick, duration, skip)
        if c and all(min(c["end"], o["end"]) - max(c["start"], o["start"]) < 10 for o in found):
            found.append(c)
    if not found:
        raise Busy("Gemini 这次挑的段落在字幕里对不上")
    return found


def _said(words, a, b):
    return " ".join(w for t, w in words if a <= t < b)


def review(title, who, words, clips):
    """The second look: score each clip on the exact words in it. Adds score, content, ok, problem
    and, for a good moment that is cut badly, the words a better cut starts and ends on."""
    shown = "\n\n".join(
        "CLIP %d (%d seconds)\n[before] %s\n[CLIP STARTS] %s [CLIP ENDS]\n[after] %s" % (
            i, c["end"] - c["start"], _said(words, c["start"] - 45, c["start"]) or "-",
            _said(words, c["start"], c["end"]), _said(words, c["end"], c["end"] + 60) or "-")
        for i, c in enumerate(clips, 1))
    answer = {int(_num(a.get("n"))): a for a in _ask(_REVIEW.format(title=title, who=who, clips=shown))}
    if not any(i in answer for i in range(1, len(clips) + 1)):
        raise Busy("Gemini 没有给出评分")
    for i, c in enumerate(clips, 1):
        a = answer.get(i) or {}
        share = _num(a.get("guest_share"))
        faults = []
        if not a:
            faults.append("没有拿到评分")
        else:
            if share < MIN_GUEST:
                faults.append("主要是主持人在说（嘉宾只占 %d%%）" % share)
            if ends_on_question(words, c["start"], c["end"]):
                faults.append("停在没回答的问题上")
            elif a.get("complete") is not True:
                faults.append("话没说完")
            if a.get("hook") is not True:
                faults.append("开头不抓人")
            if _num(a.get("score")) < MIN_SCORE:
                faults.append("不够精彩")
        if c.get("bad"):
            faults.append(c["bad"])
        c.update(score=_num(a.get("score")), content=_num(a.get("content")), ok=not faults,
                 faults=faults, problem=" ".join(str(a.get("problem_zh") or "").split())[:60],
                 first_words=a.get("first_words") or "", last_words=a.get("last_words") or "")
        log("  %d-%ds score %g, moment %g, guest %d%%: %s" % (
            c["start"], c["end"], c["score"], c["content"], share, "ok" if c["ok"] else "; ".join(faults)))
    return clips


def _recut(words, c, duration):
    """The cut the second look asked for, or None when its words are not around the clip."""
    a = _find(words, c["first_words"], after=c["start"] - 46, before=c["end"] + 30)
    if a is None:
        return None
    b = _find(words, c["last_words"], after=a + MIN_CLIP - 8, before=min(a + MAX_WITH_ANSWER, c["end"] + 61), last=True)
    if b is None:
        return None
    nxt = next((t for t, _ in words if t > b), b + 2)
    end = min(nxt - 0.05, b + 1.2)
    prev = max((t for t, _ in words if t < a), default=a - 2)
    start = max(0.0, a - (0.3 if a - prev >= 0.8 else 0.05))
    end = min(finish_exchange(words, start, end), duration)
    if not MIN_CLIP - 1 <= end - start <= MAX_WITH_ANSWER or (abs(start - c["start"]) < 1 and abs(end - c["end"]) < 1):
        return None
    return {k: v for k, v in dict(c, start=start, end=end, recut=True).items() if k != "bad"}


def choose(title, duration, words, who, clips=None):
    """(the best clip or None when none is good enough, every clip looked at, best first).
    A good moment in a bad cut is cut again and scored again before it is given up."""
    clips = review(title, who, words, clips or candidates(title, duration, words, who))
    again = [(i, _recut(words, c, duration)) for i, c in enumerate(clips)
             if not c["ok"] and c["content"] >= MIN_SCORE]
    again = [(i, c) for i, c in again if c]
    if again:
        log("  cutting %d good moment(s) again" % len(again))
        for (i, _), c in zip(again, review(title, who, words, [c for _, c in again])):
            if c["ok"] or c["score"] > clips[i]["score"]:
                clips[i] = c
    clips.sort(key=lambda c: (not c["ok"], -c["score"], -c["content"]))
    return (clips[0] if clips[0]["ok"] else None), clips


# ---------- what the owner reads ----------

def _mmss(t):
    return "%d:%02d:%02d" % (t // 3600, t % 3600 // 60, t % 60) if t >= 3600 else "%d:%02d" % (t // 60, t % 60)


def _at(url, t):
    return "%s%st=%ds" % (url, "&" if "?" in url else "?", t)


def _short(text, n):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def _line(words, url, c):
    """One candidate: its score, place, key words, what is wrong, and a link to the moment."""
    quote = c.get("quote") or _said(words, c["start"], c["end"])
    why = "；".join(c.get("faults") or []) or "也过关，分数没更高"
    if c.get("problem"):
        why += "。" + c["problem"]
    return "• %g 分 %s-%s “%s”\n  %s\n  %s" % (
        c.get("score", 0), _mmss(c["start"]), _mmss(c["end"]), _short(quote, 90), _short(why, 80), _at(url, c["start"]))


def _fit(head, lines, limit):
    """Whole entries only: Telegram cuts a caption at 1000 characters."""
    out = head
    for line in lines:
        if len(out) + len(line) + 1 > limit:
            break
        out += "\n" + line
    return out


def sent_text(pick, others, title, url, words):
    head = "🎬 %s%s\n%s%s\n%s" % (
        "%g 分 · " % pick["score"] if pick.get("score") else "", _short(pick.get("why_zh"), 120),
        "“%s”\n" % _short(pick["quote"], 200) if pick.get("quote") else "", _short(title, 120), _at(url, pick["start"]))
    return _fit(head + ("\n\n没选的候选：" if others else ""), [_line(words, url, c) for c in others], 1000)


def noted_text(clips, title, url, words):
    head = ("🔎 这期看完了，没有一段过关，所以没剪视频\n%s\n\n候选都在这里，点链接看原片：" % _short(title, 150))
    tail = ("\n\n想要哪段：双击 clip-url.cmd，粘贴链接，空一格写时间再回车，例如\n%s %s-%s"
            % (url, _mmss(clips[0]["start"]), _mmss(clips[0]["end"])))
    return _fit(head, [_line(words, url, c) for c in clips], 3800) + tail


# ---------- cutting and captions ----------

def _ass_time(t):
    t = max(0.0, t)
    return "%d:%02d:%05.2f" % (t // 3600, t % 3600 // 60, t % 60)


# stutters are dropped only on small words ("the the", "we've we've"); "pretty pretty" is emphasis
_STUTTER = set("a an the to of in on at for from with and or but so that this it it's i i'm we we've "
               "we're you he she they is was are be do does did have has had can will would just like "
               "my your our their".split())
# a line should not end on these ("...we got a / call from OpenAI")
_WEAK_END = _STUTTER | {"his", "her", "its", "as", "if", "not", "no", "kind", "sort", "very", "really"}
MAX_CHARS = 42


def caption_words(words, start, end):
    """[(time, word, turn)] for the clip: ">>" becomes a speaker change, uh/um and stutters go."""
    out, turn = [], 0
    for t, w in words:
        if not start <= t < end:
            continue
        if w.startswith(">>"):
            turn += 1
            w = w[2:].strip()
            if not w:
                continue
        n = _norm(w)
        if not n:
            continue
        if n in FILLERS:
            if out and w[-1] in ".?!" and out[-1][1][-1] not in ".?!,":
                out[-1] = (out[-1][0], out[-1][1] + w[-1], out[-1][2])
            continue
        if out and out[-1][2] == turn and n == _norm(out[-1][1]) and n in _STUTTER \
                and out[-1][1][-1] not in ",.?!":
            out[-1] = (out[-1][0], w, turn)
            continue
        out.append((t - start, w, turn))
    cap = True
    for i, (t, w, turn) in enumerate(out):
        if i and out[i - 1][2] != turn:
            cap = True
        if cap and w[:1].islower():
            out[i] = (t, w[0].upper() + w[1:], turn)
        cap = out[i][1].rstrip('"\u201d)').endswith((".", "?", "!"))
    return out


def caption_cues(cw, max_chars=MAX_CHARS, max_dur=3.2):
    """Lines of at most max_chars: a new speaker or a new sentence always starts a new line, and
    inside a sentence the breaks are balanced, prefer commas, and never leave one word alone or
    end a line on "a", "the", "of"."""
    import math
    chunks, cur = [], []
    for x in cw:
        if cur and (x[2] != cur[-1][2] or cur[-1][1].rstrip('"\u201d)').endswith((".", "?", "!"))
                    or x[0] - cur[-1][0] > 1.5):
            chunks.append(cur)
            cur = []
        cur.append(x)
    if cur:
        chunks.append(cur)
    length = lambda seg: len(" ".join(w for _, w, _ in seg))
    cues = []
    for ch in chunks:
        n = len(ch)
        dur = ch[-1][0] - ch[0][0] + 0.4
        lines = min(max(math.ceil(length(ch) / max_chars), math.ceil(dur / max_dur), 1), max(1, n // 2))
        target = length(ch) / lines
        best, back = [0.0] + [float("inf")] * n, [0] * (n + 1)
        for j in range(1, n + 1):
            for i in range(j):
                seg = ch[i:j]
                L = length(seg)
                if L > max_chars and j - i > 1:
                    continue
                c = ((L - target) / target) ** 2 + 0.15
                if j < n:
                    last = _norm(seg[-1][1])
                    c += 0.8 if last in _WEAK_END else 0
                    c -= 0.25 if seg[-1][1].endswith((",", ";")) else 0
                    c += 0.6 if seg[-1][0] - seg[0][0] > max_dur else 0
                if j - i == 1 and n > 1:
                    c += 1.2
                if best[i] + c < best[j]:
                    best[j], back[j] = best[i] + c, i
        cuts, j = [], n
        while j > 0:
            cuts.append((back[j], j))
            j = back[j]
        for i, j in reversed(cuts):
            seg = ch[i:j]
            text = re.sub(r"\.$", "", " ".join(w for _, w, _ in seg))
            cues.append([seg[0][0], seg[-1][0], text])
    # a lone word flashing for a split second is noise
    cues = [c for k, c in enumerate(cues)
            if " " in c[2] or k + 1 == len(cues) or cues[k + 1][0] - c[0] >= 0.3]
    return cues


def write_ass(words, start, end, path):
    cues = caption_cues(caption_words(words, start, end))
    lines = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1280", "PlayResY: 720", "",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
             "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
             "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             "Style: Default,Inter SemiBold,42,&H00FFFFFF,&H00FFFFFF,&H4D000000,&H4D000000,"
             "0,0,0,0,100,100,0,0,3,9,0,2,70,70,40,1", "",
             "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for i, (a, last, text) in enumerate(cues):
        b = cues[i + 1][0] if i + 1 < len(cues) else end - start
        b = min(b, max(last + 0.9, a + 0.7))
        lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (_ass_time(a), _ass_time(b), text))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def cut(ydl_opts, url, start, end, folder, words):
    """Download [start, end] of the video and burn the captions in. Path of the mp4."""
    import yt_dlp
    from yt_dlp.utils import download_range_func
    opts = dict(ydl_opts, outtmpl=os.path.join(folder, "raw.%(ext)s"),
                format="bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
                merge_output_format="mp4",
                download_ranges=download_range_func(None, [(start, end)]),
                force_keyframes_at_cuts=True)
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    raw = os.path.join(folder, "raw.mp4")
    out = os.path.join(folder, "clip.mp4")
    if not words:
        shutil.move(raw, out)
        return out
    write_ass(words, start, end, os.path.join(folder, "sub.ass"))
    fonts = os.path.join(folder, "fonts")
    shutil.copytree(FONTS, fonts, dirs_exist_ok=True)
    # relative names: the ass filter mangles Windows drive letters
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", "raw.mp4",
           "-vf", "scale=-2:'min(720,ih)',ass=sub.ass:fontsdir=fonts",
           "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
           "-af", "afade=t=in:d=0.25,areverse,afade=t=in:d=0.4,areverse",
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "clip.mp4"]
    r = subprocess.run(cmd, cwd=folder)
    if r.returncode != 0 or not os.path.exists(out):
        log("  burning captions failed, sending without them")
        shutil.move(raw, out)
    return out


# ---------- one video ----------

def _captions(ydl, info, url, options):
    try:
        words = words_of(ydl, info)
        if words:
            return words
    except Exception as exc:
        log("  captions unavailable:", getattr(exc, "code", type(exc).__name__))
    try:
        from .local_speech import words_for
        return words_for(url, options)
    except Exception as exc:
        log("  local transcription failed:", type(exc).__name__)
        return []

def _is_vertical(info, url):
    w, h = info.get("width") or 0, info.get("height") or 0
    return "/shorts/" in (url or "") or (w and h and h > w)


def _locate(long_words, short_words):
    """(start, end) seconds of a short's speech inside the full episode, or None. The whole short
    is compared with each candidate stretch, so a teaser that repeats the opening line at the top
    of the episode does not win, and jump cuts inside the short do not matter."""
    import difflib
    sw = [_norm(w.lstrip(">")) for _, w in short_words]
    sw = [w for w in sw if w and w not in FILLERS]
    if len(sw) < 12:
        return None
    lw = [_norm(w.lstrip(">")) for _, w in long_words]
    def hits(q):
        out = []
        for i in range(len(lw) - len(q) + 1):
            sc = sum(1 for k, x in enumerate(q) if lw[i + k] == x)
            if sc >= len(q) * 0.6:
                out.append(i)
        return out
    heads, tails = hits(sw[:10]), [i + 7 for i in hits(sw[-8:])]
    best = None
    for a in heads[:20]:
        for b in tails[:20]:
            if b <= a or long_words[b][0] - long_words[a][0] > 600:
                continue
            seg = [w for w in lw[a:b + 1] if w and w not in FILLERS]
            got = sum(m.size for m in difflib.SequenceMatcher(None, sw, seg, autojunk=False).get_matching_blocks())
            score = (got / len(sw), a - b)
            if best is None or score > best[0]:
                best = (score, a, b)
    if not best or best[0][0] < 0.6:
        return None
    return long_words[best[1]][0], long_words[min(best[2], len(long_words) - 1)][0]


def full_episode(info, short_words, base):
    """A channel's vertical short is usually a cut-down excerpt of a longer episode, with its own
    captions already burned in and often stopping mid-answer. Find that episode among the channel's
    recent uploads and return (url, info, words, start, end) for the same moment, finished."""
    import yt_dlp
    chan = info.get("channel_url") or info.get("uploader_url")
    if not chan or len(short_words) < 12:
        return None
    with yt_dlp.YoutubeDL(dict(base, extract_flat="in_playlist", playlistend=15)) as ydl:
        listing = ydl.extract_info(chan.rstrip("/") + "/videos", download=False) or {}
    for entry in listing.get("entries") or []:
        vid = entry.get("id")
        if not vid or vid == info.get("id") or (entry.get("duration") or 9999) < 300:
            continue
        url = "https://www.youtube.com/watch?v=%s" % vid
        try:
            with yt_dlp.YoutubeDL(base) as ydl:
                einfo = ydl.extract_info(url, download=False)
                ewords = words_of(ydl, einfo)
        except Exception as exc:
            log("  episode check failed:", type(exc).__name__)
            continue
        at = _locate(ewords, short_words) if ewords else None
        if not at:
            continue
        start = snap_start(ewords, max(0.0, at[0] - 0.2), at[1])
        end = finish_exchange(ewords, start, at[1] + 1.0, limit=(at[1] - start) + 45)
        end = min(end, start + 180, einfo.get("duration") or end)
        log("  short found in %s at %.1f-%.1f" % (url, start, end))
        return url, einfo, ewords, start, end
    return None


def _tidy(words, a, b, duration):
    """The owner's own times, moved a few seconds at most so that no sentence is cut in half."""
    starts = [t for i, (t, _) in enumerate(words) if abs(t - a) <= 3 and (not i or _ends_sentence(words, i - 1))]
    ends = [i for i, (t, _) in enumerate(words) if b - 2 <= t <= b + 5 and _ends_sentence(words, i)]
    if starts:
        a = max(0.0, min(starts, key=lambda t: abs(t - a)) - 0.05)
    if ends:
        t = words[ends[0]][0]
        nxt = words[ends[0] + 1][0] if ends[0] + 1 < len(words) else t + 2
        b = min(nxt - 0.05, t + 1.2)
    return a, min(b, duration)


def clip(url, who="the speaker", *, private=False, span=None):
    """True: a video was sent. "noted": nothing was good enough and the owner got the candidates as
    text. False or Busy: not done, try again later. span=(start, end): cut exactly that."""
    import yt_dlp
    from .notify import telegram_text, telegram_video
    base = {"quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True}
    cookies = cookies_file()
    if cookies:
        base["cookiefile"] = cookies
    with yt_dlp.YoutubeDL(base) as ydl:
        info = ydl.extract_info(url, download=False)
        duration = info.get("duration") or 0
        title = info.get("title") or url
        if duration <= 0 or info.get("is_live"):
            log("  waiting for the published recording")
            return False
        words = _captions(ydl, info, url, base)
    log("  %s (%ds, %d caption words)" % (title, duration, len(words)))
    burn, clips = True, []
    if span:
        a, b = _tidy(words, *span, duration)
        if not 0 <= a < b:
            raise Busy("时间不在这个视频里")
        pick = {"start": a, "end": b, "quote": "", "why_zh": "按你给的时间剪"}
        burn = not _is_vertical(info, url)
    else:
        whole = None
        if _is_vertical(info, url):
            try:
                episode = full_episode(info, words, base)
            except Exception as exc:
                episode = None
                log("  episode search failed:", type(exc).__name__)
            if episode:
                url, info, words, s0, e0 = episode
                title = info.get("title") or title
                duration = info.get("duration") or duration
                whole = {"start": s0, "end": e0, "quote": "", "why_zh": "短视频的完整原片（接上了后面的回答）"}
            else:
                burn = False   # a short already carries its own captions: a second layer overlaps it
        if not words:
            raise Busy("没有可用的英文字幕，没法判断哪段好")
        if not whole and duration <= MAX_CLIP:
            whole = {"start": 0.0, "end": float(duration), "quote": "", "why_zh": "短视频，整段发"}
        if whole:
            pick, clips = choose(title, duration, words, who, [whole])
            if not pick and duration > MAX_CLIP:   # the channel's own excerpt is weak: look at the rest
                pick, more = choose(title, duration, words, who)
                clips += more
        else:
            pick, clips = choose(title, duration, words, who)
        if not pick:
            log("  nothing good enough, telling the owner")
            return "noted" if telegram_text(noted_text(clips, title, url, words)) else False
    log("  clip %d-%ds: %s" % (pick["start"], pick["end"], pick.get("quote", "")[:100]))
    with tempfile.TemporaryDirectory() as d:
        path = cut(base, url, pick["start"], pick["end"], d, words if burn else [])
        if os.path.getsize(path) > 48 * 1024 * 1024:
            raise Busy("剪出来超过 48 MB，Telegram 发不了")
        others = [c for c in clips if c is not pick]
        ok = telegram_video(path, sent_text(pick, others, title, url, words),
                            _fit("“%s”" % pick["quote"] if pick.get("quote") else "", [title, _at(url, pick["start"])], 1000).strip(),
                            private=private)
    log("  sent" if ok else "  not sent: Telegram settings missing")
    return ok


# ---------- the regular check ----------

DONE = ("sent", "noted")


def _tell_stuck(it, why):
    """A video that keeps failing must not look like a video with nothing good in it."""
    from .notify import telegram_text
    try:
        return telegram_text("⏳ 这期还没剪成，不是没有好内容\n%s\n原因：%s\n%s\n到期前会继续重试。"
                             % (_short(it["name"], 150), why, it["url"]))
    except Exception as exc:
        log("  could not tell the owner:", type(exc).__name__)
        return False


def _save_state(seen):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(seen, f, ensure_ascii=False, indent=0)
    os.replace(STATE + ".tmp", STATE)


def check():
    from .sources import interviews
    seen = {}
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            seen = json.load(f)
    try:
        cur = interviews.collect({})
    except Exception as exc:
        log("  feed unavailable, checking queued clips:", type(exc).__name__)
        cur = {}
    if os.environ.get("X_BEARER_TOKEN") and os.environ.get("X_WATCH_ACCOUNTS"):
        try:
            from .resurfacing import check_x
            check_x(os.path.dirname(STATE), cur.get("_watch", {}).get("samples", {}))
        except Exception as exc:
            log("X monitor unavailable:", type(exc).__name__)

    # Only a real send is final. Legacy baselines and failed entries may re-enter.
    pending = seen.setdefault("_pending", {})
    for key, it in cur.items():
        if key.startswith("yt:") and not it.get("silent") and seen.get(key) not in DONE:
            pending.setdefault(key, {"tries": 0, "after": 0})["item"] = it
    _save_state(seen)  # a subsequent RSS outage or crash must not lose the queue
    for key, job in list(pending.items()):
        it = job["item"]
        now = time.time()
        published = datetime.fromisoformat(it["published"])
        if seen.get(key) in DONE or not interviews.in_window(published, datetime.fromtimestamp(now, timezone.utc)):
            del pending[key]
            continue
        if now < job["after"]:
            continue
        log("new:", it["name"], "|", it["detail"])
        who = it.get("who") or it["title"].split("·")[-1].strip()
        why = ""
        try:
            ok = clip(it["url"], who)
        except Exception as exc:
            why = str(exc) if isinstance(exc, Busy) else "下载或剪辑出错（%s）" % type(exc).__name__
            log("  failed:", type(exc).__name__, getattr(exc, "code", ""), why)
            if "not a bot" in str(exc):
                log("  " + BOT_HINT)
                why = "YouTube 要求重新登录，cookies 可能过期了"
            ok = False
        if ok:
            seen[key] = "noted" if ok == "noted" else "sent"
            del pending[key]
        else:
            delay = min(3600, 600 * 2 ** min(3, job["tries"]))
            job.update(tries=job["tries"] + 1, after=time.time() + delay)
            log("  retry in %d minutes" % (delay // 60))
            if why and job["tries"] >= TELL_AFTER and not job.get("told"):
                job["told"] = bool(_tell_stuck(it, why))
        _save_state(seen)
    _save_state(seen)


BOT_HINT = ("YouTube 要求登录：把浏览器导出的 youtube.com_cookies.txt 放进 %s 再试" % ROOT)


def parse_args(argv):
    """(url, (start, end) or None) from 'URL 11:21-12:10', typed as one piece or several."""
    text = " ".join(argv).strip()
    url = text.split()[0]
    rest = text[len(url):]
    m = re.search(r"(\d+(?::\d{1,2}){1,2})\s*[-–—~到]\s*(\d+(?::\d{1,2}){1,2})", rest)
    if rest.strip() and not m:
        raise Busy("时间看不懂，请写成 11:21-12:10")
    def secs(x):
        t = 0
        for part in x.split(":"):
            t = t * 60 + int(part)
        return float(t)
    return url, (secs(m[1]), secs(m[2])) if m else None


if __name__ == "__main__":
    load_env()
    if " ".join(sys.argv[1:]).strip():
        try:
            link, span = parse_args(sys.argv[1:])
            ok = clip(link, span=span)
        except Exception as e:
            ok = False
            log("failed:", str(e)[:300])
            if "not a bot" in str(e) or "Sign in" in str(e):
                log(BOT_HINT)
        sys.exit(0 if ok else 1)
    check()
