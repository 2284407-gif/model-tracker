"""Runs on Anika's own computer (YouTube refuses downloads from cloud servers).

Every run: finds Altman / Amodei / Jensen Huang interviews taking off on YouTube (same channels
and rules as the `interviews` source), and for each new one cuts the most
newsworthy ~1 minute, burns English captions into it and sends it to Telegram.

    python -m tracker.clipper              check the channels (run every 10 minutes)
    python -m tracker.clipper URL          clip one video now, whatever its views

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
MIN_CLIP, MAX_CLIP = 45, 75   # about a minute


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

Find the single most exciting moment of the whole conversation: the part people would replay and
share. Something surprising, bold, funny, emotional or revealing said by {who} (not by the host):
a striking prediction, a number nobody expected, a sharp jab, a confession, a strong opinion
people will argue about. Pick about a minute ({lo} to {hi} seconds) around it.

Cut tight. Start right where that moment begins, not on background, setup, the host's question,
"so", "and", "you know", or a long lead-in. End right after the punchline lands; no wind-down,
no "anyway", no summing up. A viewer who sees only this minute must get it and feel something.
Skip stretches that only explain, define, list or wander from point to point, even if they
are on topic.

Transcript:
{text}"""

_REPLY = (
    "\n\nReply with JSON only:\n"
    "{{\"start\": seconds, \"end\": seconds,\n"
    " \"first_words\": \"the first 8 words of the clip, copied exactly from the transcript\",\n"
    " \"last_words\": \"the last 8 words of the clip, copied exactly from the transcript\",\n"
    " \"quote\": \"the key sentence of the highlight, copied exactly from the transcript; it must be inside the clip\",\n"
    " \"why_zh\": \"one short sentence in Simplified Chinese: what the highlight is and why people will share it\"}}")

_MODELS = ("gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest")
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
        before = [i for i in idx if start + MIN_CLIP - 10 <= words[i][0] <= end - 1.0 and ok(i)]
        if before:
            return cut_after(before[-1])
        after = [i for i in idx if end - 1.0 < words[i][0] <= start + MAX_CLIP and ok(i)]
        if after:
            return cut_after(after[0])
    return end


FILLERS = {"uh", "um", "uhm", "erm", "mm", "hmm"}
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
    pending = (last_turn[0] > idx[0] and asks(*last_turn)) or (nxt and asks(*nxt))
    if not pending:
        return end
    if nxt and asks(*nxt):
        j = nxt[1]
    while j + 1 < len(words):
        k0 = j + 1
        k1 = k0
        while k1 + 1 < len(words) and not words[k1 + 1][1].startswith(">>"):
            k1 += 1
        n = sum(1 for k in range(k0, k1 + 1) if _norm(words[k][1]) not in FILLERS and _norm(words[k][1]))
        if n > LONG_TURN:
            e = k0
            while e < k1 and not full_stop(e):
                e += 1
            if words[e][0] - start <= limit:
                j = e
            break
        if words[k1][0] - start > limit:
            break
        j = k1
        if not asks(k0, k1) and j + 1 < len(words) and words[j + 1][0] - words[j][0] > 1.5:
            break   # the answer is done and nobody follows up
    t = words[j][0]
    nxt_t = words[j + 1][0] if j + 1 < len(words) else t + 2
    return max(end, min(nxt_t - 0.05, t + 1.2))


def choose(title, duration, words, who):
    """{start, end, quote, why_zh} picked by Gemini (free tier), or None."""
    import urllib.request
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        log("  GEMINI_API_KEY missing in clipper.env")
        return None
    skip = TEASER if duration > 600 else 0
    body_words = [(t, w) for t, w in words if t >= skip] or words
    prompt = _PROMPT.format(title=title, minutes=int(duration // 60), lo=MIN_CLIP,
                            hi=MAX_CLIP - 10, who=who, text=transcript(body_words)) + _REPLY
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
            pick = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
            start, end = float(pick["start"]), float(pick["end"])
        except Exception as e:
            why = ""
            if hasattr(e, "read"):
                try:
                    why = json.loads(e.read()).get("error", {}).get("message", "")
                except Exception:
                    pass
            log("  %s failed: %s %s" % (model, str(e)[:80], why[:160]))
            continue
        # the model's seconds are often off, and its words can point elsewhere: the clip must
        # contain the quote we show in the message, found in the captions, or nothing is sent
        q0 = _find(words, pick.get("quote"), after=skip)
        q1 = _find(words, pick.get("quote"), after=skip, last=True)
        if q0 is None or q1 is None or q1 < q0:
            log("  %s: quote not found in the captions, not trusted" % model)
            continue
        s2 = _find(words, pick.get("first_words"), after=max(skip, q1 - MAX_CLIP), before=q0 + 0.5)
        start = s2 - 0.3 if s2 is not None and s2 >= q0 - 30 else max(skip, q0 - 12)   # short lead-in
        e2 = _find(words, pick.get("last_words"), after=q1 - 0.5, before=start + MAX_CLIP + 15, last=True)
        end = e2 + 1.0 if e2 is not None else q1 + 3
        if end - start > MAX_CLIP:   # keep the quote, drop lead-in first
            start = max(start, min(q0 - 3, end - MAX_CLIP))
        log("  quote at %.1f-%.1f, clip %.1f-%.1f" % (q0, q1, start, end))
        start = max(float(skip), min(start, duration - MIN_CLIP))
        if not start + MIN_CLIP <= end <= start + MAX_CLIP:   # about a minute, never a 20 s scrap
            end = min(duration, max(end, start + MIN_CLIP), start + MAX_CLIP)
        start = snap_start(words, start, min(end, duration))
        end = snap_end(words, start, min(end, duration))
        end = min(end, start + MAX_CLIP, duration)
        end = min(finish_exchange(words, start, end), duration)   # never stop on an unanswered question
        if end - start < MIN_CLIP or start > q0 + 0.5 or end < q1:
            log("  %s: cut %.1f-%.1f would miss the quote, not trusted" % (model, start, end))
            continue
        log("  %.1f-%.1f (whole sentences)" % (start, end))
        pick.update(start=start, end=end)
        return pick
    return None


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

def _backup_pick(duration, words, chapters):
    """A missing model verdict must not veto a clip. Prefer a complete spoken passage."""
    skip = TEASER if duration > 600 else 0
    candidates = [i for i, (t, word) in enumerate(words) if skip <= t <= duration - MIN_CLIP
                  and (not i or _ends_sentence(words, i - 1)) and word.lower() not in CONNECTORS]
    if candidates:
        def score(i):
            t = words[i][0]
            text = " ".join(w for at, w in words[i:i + 190] if at - t < 55)
            return len(set(re.findall(r"\b(?:ai|model|training|open.source|agent|cost|"
                                      r"release|billion|million|first|\d[\d.,]*%?)\b", text.lower())))
        i = max(candidates, key=score)
        start = max(0, words[i][0] - 0.06)
        end = snap_end(words, start, min(start + 60, duration))
        why = "采访选段 · 按字幕选取"
    else:
        # No transcript: prefer a chapter boundary, not an invented quote.
        start = skip
        for chapter in chapters:
            at = chapter.get("start_time") or 0
            if at and skip <= at <= duration - MIN_CLIP and (chapter.get("end_time") or duration) - at >= MIN_CLIP:
                start = at
                break
        end = start + 60
        why = "采访选段 · 按时间截取"
    return {"start": start, "end": min(duration, start + MAX_CLIP, max(start + MIN_CLIP, end)),
            "quote": "", "why_zh": why}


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


def clip(url, who="the speaker", *, private=False):
    import yt_dlp
    from .notify import telegram_video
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
    burn = True
    episode = None
    if _is_vertical(info, url):
        try:
            episode = full_episode(info, words, base)
        except Exception as exc:
            log("  episode search failed:", type(exc).__name__)
        if episode:
            url, info, words, s0, e0 = episode
            title = info.get("title") or title
            duration = info.get("duration") or duration
        else:
            burn = False   # a short already carries its own captions: a second layer overlaps it
    if episode:
        pick = {"start": s0, "end": e0, "quote": "", "why_zh": "短视频的完整原片（接上了后面的回答）"}
    elif duration <= MAX_CLIP:
        pick = {"start": 0.0, "end": float(duration), "quote": "", "why_zh": "短视频，整段发"}
    else:
        pick = None
        if words:
            try:
                pick = choose(title, duration, words, who)
            except Exception as exc:
                log("  selector unavailable:", type(exc).__name__)
        if not pick:
            pick = _backup_pick(duration, words, info.get("chapters") or [])
    if not words:
        pick["why_zh"] += "（无可用字幕）"
    log("  clip %d-%ds: %s" % (pick["start"], pick["end"], pick.get("quote", "")[:100]))
    with tempfile.TemporaryDirectory() as d:
        path = cut(base, url, pick["start"], pick["end"], d, words if burn else [])
        if os.path.getsize(path) > 48 * 1024 * 1024:
            log("  clip over 48 MB, not sent")
            return False
        link = "%s&t=%ds" % (url, pick["start"]) if "?" in url else url
        caption = "🎬 %s\n%s%s\n%s" % (
            pick.get("why_zh", ""), ("“%s”\n" % pick["quote"]) if pick.get("quote") else "",
            title, link)
        ok = telegram_video(path, caption, private=private)
    log("  sent" if ok else "  not sent: Telegram settings missing")
    return ok


# ---------- the regular check ----------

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
        if key.startswith("yt:") and not it.get("silent") and seen.get(key) != "sent":
            pending.setdefault(key, {"tries": 0, "after": 0})["item"] = it
    _save_state(seen)  # a subsequent RSS outage or crash must not lose the queue
    for key, job in list(pending.items()):
        it = job["item"]
        now = time.time()
        published = datetime.fromisoformat(it["published"])
        if seen.get(key) == "sent" or not interviews.in_window(published, datetime.fromtimestamp(now, timezone.utc)):
            del pending[key]
            continue
        if now < job["after"]:
            continue
        log("new:", it["name"], "|", it["detail"])
        who = it.get("who") or it["title"].split("·")[-1].strip()
        try:
            ok = clip(it["url"], who)
        except Exception as exc:
            log("  failed:", type(exc).__name__, getattr(exc, "code", ""))
            if "not a bot" in str(exc):
                log("  " + BOT_HINT)
            ok = False
        if ok:
            seen[key] = "sent"
            del pending[key]
        else:
            delay = min(3600, 600 * 2 ** min(3, job["tries"]))
            job.update(tries=job["tries"] + 1, after=time.time() + delay)
            log("  retry in %d minutes" % (delay // 60))
        _save_state(seen)
    _save_state(seen)


BOT_HINT = ("YouTube 要求登录：把浏览器导出的 youtube.com_cookies.txt 放进 %s 再试" % ROOT)

if __name__ == "__main__":
    load_env()
    if len(sys.argv) > 1:
        try:
            ok = clip(sys.argv[1])
        except Exception as e:
            ok = False
            log("failed:", str(e)[:300])
            if "not a bot" in str(e) or "Sign in" in str(e):
                log(BOT_HINT)
        sys.exit(0 if ok else 1)
    check()
