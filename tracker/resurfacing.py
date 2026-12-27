"""Link-only alerts. Keep old clips out of the new-interview/download pipeline."""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config, notify
from .util import fmt_et

HOUR = 3600
DAY = 24 * HOUR
ARCHIVE_SIZE = 100


def _remember(state, samples):
    """Keep a bounded index even after a clip falls out of YouTube's short feeds."""
    archive = state.setdefault("archive", {})
    for vid, item in config.INTERVIEW_ARCHIVE.items():
        archive.setdefault(vid, {}).update(item)
    for vid, item in samples.items():
        archive.setdefault(vid, {}).update({k: item[k] for k in ("title", "published", "channel")})
    recent = [k for k in archive if k not in config.INTERVIEW_ARCHIVE]
    recent.sort(key=lambda k: archive[k]["published"], reverse=True)
    for vid in recent[ARCHIVE_SIZE:]:
        del archive[vid]
    return archive


def _old(item, now):
    dt = datetime.fromisoformat(item["published"])
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (now - dt.timestamp()) >= (config.INTERVIEW_MAX_AGE_DAYS + 1) * DAY


def _refresh(archive, samples, now):
    """Rotate a small number of off-feed lookups. Never count a cached value as a new reading."""
    from .sources.yt_fallback import watch_info
    due = [k for k, v in archive.items() if k not in samples and _old(v, now)
           and now - v.get("checked", 0) >= 6 * HOUR]
    failures = 0
    for vid in sorted(due, key=lambda k: archive[k].get("checked", 0))[:4]:
        archive[vid]["checked"] = now
        try:
            samples[vid] = watch_info(vid)
        except Exception as exc:
            failures += 1
            if getattr(exc, "code", 0) == 429:
                break
    if failures:
        print("  recheck: %d unavailable, retaining previous observations" % failures)


def _growth(item, views, now):
    """Only compare observations taken after the clip aged out of the new feed."""
    if not isinstance(views, int) or views < 1 or not _old(item, now):
        return None
    points = [p for p in item.get("points", []) if 0 <= now - p[0] <= DAY]
    if points and views < points[-1][1]:  # counter correction: establish a fresh baseline
        points = []
    if not points or now - points[-1][0] >= 1800:
        points.append([now, views])
    item["points"] = points
    elapsed, gain = now - points[0][0], views - points[0][1]
    if elapsed <= 0 or gain < config.REVIVAL_MIN_GAIN:
        return None
    if gain < 50_000 and gain * 5 < points[0][1]:
        return None
    return "原片 %s · %.1f 小时内增加 %s 次播放 · 现有 %s" % (
        item["published"][:10], elapsed / HOUR, format(gain, ","), format(views, ","))


def _deliver(state, events, now, source):
    """Send privately, never a media file. Only successful deliveries start the cooldown."""
    sent = {k: t for k, t in state.get("sent", {}).items()
            if now - t < config.REVIVAL_COOLDOWN_DAYS * DAY}
    state["sent"] = sent
    for event in events:
        if event["key"] in sent:
            continue
        items = [{k: event[k] for k in ("name", "url", "detail")}]
        if event.get("original_url"):
            items.append({"name": "查看原始来源" if event["old"] else "核对可能的来源",
                          "url": event["original_url"]})
        alert = {"private": True, "company": "Tracker", "source": source, "discovered": fmt_et(),
                 "headline": "旧视频重新走热 · 非新采访" if event["old"] else "热门视频 · 原片待核",
                 "items": items}
        if notify.send(alert, None):
            sent[event["key"]] = now


def youtube(state, samples, quiet=False):
    """Called by Actions only. Avoid duplicate alerts from the desktop clipper."""
    now = int(time.time())
    archive = _remember(state, samples)
    observations = dict(samples)
    if now - state.get("last_refresh", 0) >= 1800:
        state["last_refresh"] = now
        _refresh(archive, observations, now)
    events = []
    for vid, sample in observations.items():
        if vid not in archive:
            continue
        item = archive[vid]
        item["checked"] = now
        detail = _growth(item, sample.get("views"), now)
        if detail:
            events.append({"key": "yt:" + vid, "old": True, "name": item["title"],
                           "url": "https://www.youtube.com/watch?v=" + vid, "detail": detail})
    print("  archive: %d tracked, %d sampled, %d rising" % (len(archive), len(observations), len(events)))
    if not quiet:
        _deliver(state, events, now, "YouTube")


def check_x(folder, samples):
    """Optional local-only source: opt in with BOTH settings. No paid queries by default."""
    token = os.environ.get("X_BEARER_TOKEN")
    accounts = [s.strip().lstrip("@") for s in os.environ.get("X_WATCH_ACCOUNTS", "").split(",")
                if s.strip()]
    if not token or not accounts:
        return
    from .sources import x_clips
    path = Path(folder) / "x_clips.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    now = int(time.time())
    archive = _remember(state, samples)

    def save():
        path.parent.mkdir(exist_ok=True, parents=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    if now - state.get("last_check", 0) >= HOUR:
        state["last_check"] = now
        save()  # throttle errors, too
        events = x_clips.fetch(token, accounts, datetime.fromtimestamp(now, timezone.utc), archive)
        _deliver(state, events, now, "X")
    save()
