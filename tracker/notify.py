"""Send alerts to Telegram and/or Discord. Without credentials it only prints.

Telegram: every alert goes to the owner's private chat. A connected group (see groups.py)
gets a copy. Notices about the tracker itself go to the private chat only.
"""
import html
import json
import os
import re
import subprocess
import time
import uuid
import urllib.error
import urllib.request

from . import groups
from .util import UA


def _post(url, body, ctype):
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": ctype, "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _multipart(fields, files):
    b = "----tracker" + uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                % (b, k, v)).encode()
    for k, (fname, data, ctype) in files.items():
        out += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
                "Content-Type: %s\r\n\r\n" % (b, k, fname, ctype)).encode()
        out += data + b"\r\n"
    out += ("--%s--\r\n" % b).encode()
    return bytes(out), "multipart/form-data; boundary=" + b


def _caption(alert, private=True):
    """English for groups, Chinese (alert["zh"], see chinese.py) for the owner."""
    zh = (alert.get("zh") or {}) if private else {}
    lines = ["<b>%s</b>" % html.escape(zh.get("title") or alert["headline"])]
    if alert.get("verdict"):
        if private:
            lines.insert(0, html.escape(alert["verdict"]))
        else:  # the reason is a note to the owner: a group only sees its emoji
            lines[0] = html.escape(alert["verdict"].split(" ")[0]) + " " + lines[0]
    if alert.get("subline"):
        lines.append(html.escape(alert["subline"]))
    foot = ("<i>发现时间 %s · 来源 %s</i>" if private else "<i>%s · %s</i>") % (html.escape(alert["discovered"]), html.escape(alert["source"]))
    more, size = alert.get("more") or 0, sum(map(len, lines)) + len(foot) + 40
    for n, it in enumerate(alert["items"]):
        name = html.escape(it["name"])
        if it.get("url"):
            name = '<a href="%s">%s</a>' % (html.escape(it["url"], quote=True), name)
        if zh.get("items"):
            line = "• " + name + "\n   " + html.escape(zh["items"][n])
        else:
            line = "• " + name + (("\n   <code>%s</code>" % html.escape(it["detail"]))
                                  if it.get("detail") else "")
        # Telegram counts the text without tags and refuses a cut-off tag: drop whole items
        seen = len(html.unescape(re.sub(r"<[^>]+>", "", line))) + 1
        if size + seen > 1000:
            more += len(alert["items"]) - n
            break
        size += seen
        lines.append(line)
    if more:
        lines.append(("还有 %d 条" if private else "+ %d more") % more)
    lines.append(foot)
    return "\n".join(lines)


def _retry(send, waits=(3, 15)):
    """Network trouble or Telegram's rate limit must not lose an alert."""
    for wait in waits + (None,):
        try:
            return send()
        except urllib.error.HTTPError as e:
            if wait is None or (e.code != 429 and e.code < 500):
                raise  # refused: the same message would be refused again
            if e.code == 429:
                wait = min(60, int(e.headers.get("Retry-After") or wait) + 1)
        except OSError:
            if wait is None:
                raise
        time.sleep(wait)


def _to_groups(send_one):
    """Call send_one(chat_id) for every connected group. True if at least one got it."""
    ok = False
    for cid in groups.connected():
        try:
            try:
                send_one(cid)
            except urllib.error.HTTPError as e:
                try:
                    new = json.loads(e.read()).get("parameters", {}).get("migrate_to_chat_id")
                except Exception:
                    new = None
                if not new:
                    raise
                groups.move(cid, new)
                send_one(new)
            ok = True
        except Exception as e:  # the log is public: no chat ids here
            print("  ! a group could not be reached:", str(e)[:80])
    return ok


def telegram(alert, png):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    base = "%s/bot%s/" % (groups.API, tok)

    def send_one(cid, private=False):
        cap = _caption(alert, private)
        if png:
            body, ctype = _multipart({"chat_id": cid, "caption": cap, "parse_mode": "HTML"},
                                     {"photo": ("card.png", png, "image/png")})
            _post(base + "sendPhoto", body, ctype)
        else:
            body = json.dumps({"chat_id": cid, "text": cap, "parse_mode": "HTML",
                               "disable_web_page_preview": True}).encode()
            _post(base + "sendMessage", body, "application/json")

    def send_plain(cid):
        """Text only, no formatting: nothing in it that Telegram could refuse."""
        text = re.sub(r"<[^>]+>", "", _caption(alert))
        urls = [i["url"] for i in alert["items"] if i.get("url")][:1]
        body = json.dumps({"chat_id": cid, "text": "\n".join([html.unescape(text)] + urls)}).encode()
        _post(base + "sendMessage", body, "application/json")

    if alert.get("group_only"):
        ok = _to_groups(send_one)
        print("  group only:", "sent" if ok else "NOT sent")
        return ok
    try:
        _retry(lambda: send_one(chat, private=True))
    except Exception as e:
        print("  ! private chat refused the card, sending text:", str(e)[:80])
        _retry(lambda: send_plain(chat))
    if alert.get("company") != "Tracker" and not alert.get("private"):
        _to_groups(send_one)
    return True


def _video_fields(path):
    """Some Telegram clients initially show a square, zero-second placeholder."""
    try:
        raw = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height:format=duration", "-of", "json", path],
            stderr=subprocess.DEVNULL, timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        info = json.loads(raw)
        video = info["streams"][0]
        return {"width": video["width"], "height": video["height"],
                "duration": max(1, round(float(info["format"]["duration"])))}
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, IndexError, TypeError):
        return {}


def telegram_video(path, caption, group_caption=None, *, private=False):
    """Send an mp4 to the same place as the alerts. False without credentials.
    group_caption: the English text for groups, when `caption` is in Chinese.
    private=True sends a requested backfill to the owner only."""
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    with open(path, "rb") as f:
        data = f.read()
    fields = _video_fields(path)

    def send_one(cid, text=group_caption or caption):
        body, ctype = _multipart({"chat_id": cid, "caption": text[:1000], "supports_streaming": "true", **fields},
                                 {"video": (os.path.basename(path), data, "video/mp4")})
        response = json.loads(_post("%s/bot%s/sendVideo" % (groups.API, tok), body, ctype))
        if not response.get("ok") or not response.get("result", {}).get("message_id"):
            raise RuntimeError("Telegram did not confirm video delivery")

    _retry(lambda: send_one(chat, caption))
    if not private:
        _to_groups(send_one)
    return True


def telegram_text(text):
    """A plain note to the owner's private chat only. False without credentials."""
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    body = json.dumps({"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True}).encode()

    def send_one():
        if not json.loads(_post("%s/bot%s/sendMessage" % (groups.API, tok), body, "application/json")).get("ok"):
            raise RuntimeError("Telegram did not confirm the message")

    _retry(send_one)
    return True


def discord(alert, png):
    hook = os.environ.get("DISCORD_WEBHOOK_URL")
    if not hook or alert.get("private") or alert.get("group_only"):
        return False
    desc = "\n".join(
        "• **%s**%s" % (("[%s](%s)" % (it["name"], it["url"])) if it.get("url") else it["name"],
                        ("\n  `%s`" % it["detail"]) if it.get("detail") else "")
        for it in alert["items"])
    if alert.get("more"):
        desc += "\n+ %d more" % alert["more"]
    if alert.get("verdict"):
        desc = alert["verdict"] + "\n" + desc
    embed = {
        "title": alert["headline"][:250],
        "description": desc[:4000],
        "color": int(alert["color"].lstrip("#"), 16),
        "fields": [{"name": "Discovered", "value": alert["discovered"], "inline": True},
                   {"name": "Source", "value": alert["source"][:1000], "inline": True}],
        "footer": {"text": alert["brand"]},
    }
    payload = {"username": alert["brand"], "content": "@" + alert["company"], "embeds": [embed]}
    if png:
        embed["image"] = {"url": "attachment://card.png"}
        body, ctype = _multipart({"payload_json": json.dumps(payload)},
                                 {"files[0]": ("card.png", png, "image/png")})
        _post(hook, body, ctype)
    else:
        _post(hook, json.dumps(payload).encode(), "application/json")
    return True


def send(alert, png):
    sent = []
    for fn in (telegram, discord):
        try:
            if fn(alert, png):
                sent.append(fn.__name__)
        except Exception as e:
            print("  ! %s failed: %s" % (fn.__name__, e))
    if not sent:
        print("  (no Telegram/Discord configured, printed only)")
    return sent
