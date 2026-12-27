"""Run every source once, compare with saved state, alert on anything new.

python -m tracker.run            normal run (used by GitHub Actions)
python -m tracker.run --dry      no messages, cards saved to out/, state not saved
python -m tracker.run --test     send one sample alert to check Telegram/Discord
python -m tracker.run --only openrouter,npm_packages
"""
import argparse
import importlib
import json
import os
import signal
import sys
import time
import traceback

from . import config, filters, groups, notify
from .util import company_of, fmt_et

SOURCES = ["arena", "openrouter", "modelsdev", "apis", "gcp_billing", "huggingface",
           "github_prs", "sync_notes", "sdk_files", "npm_packages", "web_pages", "catalogs", "web_apps", "news", "api_probe", "gcp_quotas", "apps", "interviews",
           "clips"]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "state")
OUT = os.path.join(ROOT, "out")
FAIL_ALERT_AFTER = 6
# A source that hangs is stopped after this many seconds so the others still run.
SOURCE_TIMEOUT = {"apps": 15 * 60, "clips": 8 * 60}
DEFAULT_TIMEOUT = 5 * 60


def _timeout(signum, frame):
    raise TimeoutError("source took too long")
# Sources that report bare model IDs: an ID already seen in any of them is not
# reported again (the same model shows up in several SDKs and packages).
ID_SOURCES = {"sync_notes", "sdk_files", "npm_packages", "modelsdev", "apis", "web_pages", "catalogs", "apps", "web_apps"}
# A new model can add dozens of price lines at once, so these get a higher limit.
FLOOD_LIMITS = {"gcp_billing": 600, "modelsdev": 300, "catalogs": 300, "web_apps": 400}

SOURCE_LABEL = {
    "arena": "LMArena",
    "openrouter": "OpenRouter API",
    "modelsdev": "models.dev",
    "apis": "official API",
    "gcp_billing": "Google Cloud Billing",
    "huggingface": "Hugging Face",
    "github_prs": "GitHub PRs",
    "sync_notes": "models.dev sync",
    "sdk_files": "SDK source",
    "npm_packages": "npm",
    "web_pages": "web page",
    "catalogs": "model catalogue",
    "apps": "app download",
    "web_apps": "web app code",
    "news": "official blog",
    "api_probe": "official API",
    "gcp_quotas": "Google Cloud quotas",
    "interviews": "YouTube",
    "clips": "Twitch",
}


def load(name):
    p = os.path.join(STATE, name + ".json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(name, data):
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=0, sort_keys=True)
        f.write("\n")


def build_alerts(source, new_items):
    groups = {}
    for it in new_items:
        company, color = company_of(it["id"] + " " + it.get("org", "") + " " + it.get("group", ""))
        if company == "Other":  # the id can be cut short: fal_ai/minimax/h3-max
            company, color = company_of(it["name"])
        groups.setdefault((it["title"], company, color), []).append(it)
    alerts = []
    for (title, company, color), items in sorted(groups.items()):
        items.sort(key=lambda i: (i.get("order", 0), i["name"]))
        shown = items[:config.MAX_ITEMS_PER_MESSAGE]
        alerts.append({
            "headline": title,
            "company": company,
            "color": color,
            "items": shown,
            "more": len(items) - len(shown),
            "subline": items[0].get("subline", ""),
            "discovered": fmt_et(),
            "source": SOURCE_LABEL.get(source, source),
            "brand": config.BRAND,
        })
    return alerts


def render_png(alert):
    try:
        from .card import render
        return render(alert["company"], alert["color"], alert["headline"],
                      [(i["name"], i.get("detail", "")) for i in alert["items"]],
                      alert["discovered"], alert["source"], alert["brand"], alert["more"],
                      alert.get("subline", ""))
    except Exception as e:
        print("  ! card render failed:", e)
        return None


def deliver(alert, dry, n=[0]):
    if alert["source"] == SOURCE_LABEL["clips"] and alert["company"] != "Tracker":
        # Gemini watched it already; the clip itself is the message, without a card
        from .sources import clips
        for it in alert["items"]:
            print("CLIP", it["who"], "|", it["name"], "|", it["url"])
            if dry or clips.send(it):
                continue
            en = it.get("en") or it["name"]
            notify.send(dict(alert, verdict="🎬 直播切片，视频没下下来，点链接看", more=0, items=[
                dict(it, name=en)], zh={"title": alert["headline"], "items": [it.get("zh") or en]}), None)
        return
    if alert["source"] == SOURCE_LABEL["interviews"]:
        alert["verdict"] = "🎬 新采访，可以截片段"  # not a leak: the judge would drop it
    elif alert.get("company") != "Tracker":  # health and flood notices always go out
        from .judge import judge
        v = judge(alert, fmt_et())
        if v:
            verdict, reason = v
            print("JUDGE %s: %s" % (verdict, reason))
            if verdict == "skip" and alert["headline"].startswith("Open weights") and any(
                    i.get("known") for i in alert["items"]):
                verdict = "look"  # first weights of a model people already talk about
            if verdict == "skip" and alert["source"] in ("LMArena", "OpenRouter API", "official API", "Google Cloud quotas"):
                verdict = "look"  # these sources rarely carry junk: never drop them
            if verdict == "skip" and any(i.get("must_send") for i in alert["items"]):
                verdict = "look"
            if verdict == "skip":
                print("SKIPPED [%s] %s" % (alert["company"], alert["headline"]))
                for it in alert["items"]:
                    print("   -", it["name"], "|", it.get("detail", ""))
                return
            alert["verdict"] = ("🔥 值得发：" if verdict == "post" else "👀 可以看看：") + reason
    png = render_png(alert)
    print("ALERT [%s] %s" % (alert["company"], alert["headline"]))
    for it in alert["items"]:
        print("   -", it["name"], "|", it.get("detail", ""))
    if dry:
        os.makedirs(OUT, exist_ok=True)
        n[0] += 1
        if png:
            with open(os.path.join(OUT, "alert-%02d.png" % n[0]), "wb") as f:
                f.write(png)
        return
    if alert.get("company") != "Tracker":
        from .chinese import translate
        alert["zh"] = translate(alert)
    notify.send(alert, png)
    if alert["source"] == SOURCE_LABEL["interviews"]:
        from .video import send as send_video
        for it in alert["items"]:
            if it.get("url"):
                send_video(it["url"], "%s\n%s" % (it["name"], it["url"]))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--replay", default="", help="app:regex, send the card for a feature already out")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)

    # a test run does not keep its state, so it must not use up the bot's updates
    if not (a.dry or a.test):
        groups.sync()
    if a.replay:
        # "antigravity-cli:bots?" = pretend the last version had nothing matching bots?
        from .sources import apps
        # "group/antigravity-cli:bots?" = send it to the groups only
        to_group = a.replay.startswith("group/")
        key, _, hidden = a.replay.removeprefix("group/").partition(":")
        for alert in build_alerts("apps", apps.replay(key, hidden)):
            alert["group_only" if to_group else "private"] = True
            deliver(alert, a.dry)
        return 0
    if a.test:
        alert = build_alerts("openrouter", [{
            "id": "example-model-1", "name": "Test alert from your tracker",
            "detail": "If you can see this, notifications work", "url": "",
            "group": "test", "title": "Tracker test message"}])[0]
        alert["company"] = "Tracker"  # private chat only
        deliver(alert, a.dry)
        return 0

    only = [s for s in a.only.split(",") if s] or SOURCES
    # After a change to the watch lists or matching rules, re-baseline quietly once.
    quiet = load("_rules") != config.RULES_VERSION
    if quiet:
        print("rules changed: this run records everything without alerts")
    health = load("_health") or {}
    seen = set(load("_seen_ids") or [])
    seen_core = set(load("_seen_core") or [])
    if not seen_core:
        # first run with filtering: learn every model already on record
        for src in SOURCES:
            for v in (load(src) or {}).values():
                seen_core |= filters.cores_of(src, v)
        print("learned %d known models" % len(seen_core))
    if not any(c.startswith("hf:") for c in seen_core):
        # models whose weights were already on Hugging Face are not news
        seen_core |= {filters.weights_key(v) for v in (load("huggingface") or {}).values()}
    for name in only:
        print("== %s" % name)
        mod = importlib.import_module("tracker.sources." + name)
        prev = load(name)
        t0 = time.time()
        signal.signal(signal.SIGALRM, _timeout)
        signal.alarm(SOURCE_TIMEOUT.get(name, DEFAULT_TIMEOUT))
        try:
            cur = mod.collect(prev)
            signal.alarm(0)
            print("  (%ds)" % (time.time() - t0))
        except Exception as e:
            signal.alarm(0)
            traceback.print_exc()
            h = health.setdefault(name, {"fails": 0})
            h["fails"] += 1
            h["last_error"] = str(e)[:300]
            if h["fails"] == FAIL_ALERT_AFTER:
                deliver({"headline": "Tracker source failing: %s" % name, "company": "Tracker",
                         "color": "#ed4245", "items": [{"name": name, "detail": h["last_error"][:120]}],
                         "more": 0, "discovered": fmt_et(), "source": "health check",
                         "brand": config.BRAND}, a.dry)
            continue
        health[name] = {"fails": 0, "last_ok": fmt_et(), "count": len(cur)}

        if prev is None:
            print("  first run: saved %d items as baseline, no alerts" % len(cur))
            shown = [v["name"] for v in cur.values() if not v.get("silent")]
            print("  sample:", shown[:: max(1, len(shown) // 15)][:15])
            merged = cur
            if name in ID_SOURCES:
                seen |= {v["id"] for v in cur.values() if not v.get("silent")}
        else:
            # A target added to config later (new org, repo, package) starts with
            # a quiet baseline instead of reporting everything it already has.
            known_groups = {v.get("group") for v in prev.values()}
            added = [v for k, v in cur.items() if k not in prev and v.get("group") not in known_groups]
            if added:
                print("  new targets, baselined quietly: %s" % sorted({v["group"] for v in added}))
                if name in ID_SOURCES:
                    seen |= {v["id"] for v in added}
            new = [dict(v, key=k) for k, v in cur.items()
                   if k not in prev and not v.get("silent") and v.get("group") in known_groups]
            if name in ID_SOURCES:
                fresh, ids = [], set()
                for it in new:
                    if it["id"] not in seen and it["id"] not in ids:
                        fresh.append(it)
                        ids.add(it["id"])
                new = fresh
                seen |= ids
            if name == "huggingface":
                new.sort(key=filters.compressed)  # the full weights speak for their INT4 copy
            useful = [it for it in new if filters.useful(name, it, seen_core)]
            if name == "huggingface":
                for it in list(useful):
                    if mod.add_weights(it) is not True and it.get("known"):
                        # nothing to download yet: forget the repo and look again next run
                        useful.remove(it)
                        cur.pop(it["key"], None)
                        seen_core.discard(filters.weights_key(it))
            print("  %d items, %d new, %d worth sending" % (len(cur), len(new), len(useful)))
            for it in new:
                if it not in useful:
                    print("   skip:", it["name"][:100])
            new = useful
            if quiet:
                for it in new[:30]:
                    print("   quiet:", it["name"], "|", it.get("detail", ""))
            elif len(new) > FLOOD_LIMITS.get(name, config.FLOOD_LIMIT):
                print("  flood guard: %d new items, re-baselining quietly" % len(new))
                deliver({"headline": "%s changed a lot (%d new items)" % (name, len(new)),
                         "company": "Tracker", "color": "#f0b232",
                         "items": [{"name": i["name"], "detail": i.get("detail", "")}
                                   for i in new[:5]],
                         "more": max(0, len(new) - 5), "discovered": fmt_et(),
                         "source": SOURCE_LABEL.get(name, name), "brand": config.BRAND}, a.dry)
            else:
                for alert in build_alerts(name, new):
                    deliver(alert, a.dry)
            merged = dict(prev)
            merged.update(cur)
        for k, v in cur.items():
            if prev is None or k not in prev:
                seen_core |= filters.cores_of(name, v)
        if not a.dry:
            save(name, merged)
        if name == "interviews" and not a.dry:
            # Keep rolling view counts separate from the permanent new-video IDs.
            try:
                from . import resurfacing
                history = load("interview_history") or {}
                resurfacing.youtube(history, cur["_watch"]["samples"], quiet=quiet or prev is None)
                save("interview_history", history)
            except Exception:
                traceback.print_exc()
    if not a.dry:
        save("_health", health)
        save("_seen_ids", sorted(seen))
        save("_seen_core", sorted(seen_core))
        if not a.only:
            save("_rules", config.RULES_VERSION)
    return 0


if __name__ == "__main__":
    sys.exit(main())
