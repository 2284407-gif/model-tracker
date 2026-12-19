"""LMArena: every model (including anonymous codenames) the arena page ships to
the browser. Each checkpoint has a UUIDv7 id whose first 48 bits are the time
it was created, which is shown as the checkpoint time."""
import re
from datetime import datetime, timezone

from ..util import fmt_et, http_get

NAME = "arena"
PAGES = [("Text Arena", "https://lmarena.ai/?mode=direct"), ("Code Arena", "https://lmarena.ai/code")]
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/140.0 Safari/537.36")

_NAME = re.compile(r'"publicName":"([^"]+)"')
_ID = re.compile(r'"id":"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"')
_ORG = re.compile(r'"organization":"([^"]*)"')
_PROV = re.compile(r'"provider":"([^"]*)"')


def _nearest(rx, text, pos, span=2500):
    best, dist = None, span + 1
    lo = max(0, pos - span)
    for m in rx.finditer(text, lo, pos + span):
        d = abs(m.start() - pos)
        if d < dist:
            best, dist = m.group(1), d
    return best


def _uuid_time(u):
    try:
        ms = int(u.replace("-", "")[:12], 16)
        dt = datetime.fromtimestamp(ms / 1000, timezone.utc)
        if 2023 <= dt.year <= 2035:
            return dt
    except ValueError:
        pass
    return None


def collect(prev):
    prev = prev or {}
    cur, errors = {}, []
    for arena, page in PAGES:
        try:
            body = http_get(page, {"User-Agent": BROWSER_UA, "Accept": "text/html"}).decode(
                "utf-8", "replace")
        except Exception as e:
            errors.append("%s: %s" % (page, e))
            continue
        text = body.replace('\\"', '"')
        for m in _NAME.finditer(text):
            name = m.group(1)
            uid = _nearest(_ID, text, m.start())
            org = _nearest(_ORG, text, m.start()) or ""
            if not uid or len(name) < 2:
                continue
            if uid in cur:
                if arena not in cur[uid]["arenas"]:
                    cur[uid]["arenas"].append(arena)
                continue
            cur[uid] = {"id": name.lower(), "name": name, "org": org, "arenas": [arena],
                        "prov": _nearest(_PROV, text, m.start()) or "", "url": "https://lmarena.ai",
                        "group": "LMArena", "title": "New Arena checkpoint"}
    if not cur:
        raise RuntimeError("; ".join(errors) or "no models found on arena page")
    # the checkpoint this one replaces: the newest earlier id with the same name
    older = {}
    for uid, v in prev.items():
        if uid not in cur:
            older.setdefault(v.get("name"), []).append(uid)
    for uid, v in cur.items():
        created = _uuid_time(uid)
        before = sorted(older.get(v["name"], []))
        parts = [v["org"] or "unknown org", " + ".join(v.pop("arenas")),
                 ("built " + fmt_et(created)) if created else "", "id " + uid]
        if before:
            parts.append("previous " + before[-1])
        v["detail"] = " · ".join(x for x in parts if x)
        v.pop("prov", None)
    return cur
