"""Send alerts to Telegram and/or Discord. Without credentials it only prints.

Telegram: alerts go to the connected group (see groups.py), or to the private chat when
no group is connected or none could be reached. Notices about the tracker itself always
go to the private chat.
"""
import html
import json
import os
import re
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
    lines = ["<b>%s</b>" % html.escape(alert["headline"])]
    if alert.get("verdict"):
        if private:
            lines.insert(0, html.escape(alert["verdict"]))
        else:  # the reason is a note to the owner: a group only sees its emoji
            lines[0] = html.escape(alert["verdict"].split(" ")[0]) + " " + lines[0]
    if alert.get("subline"):
        lines.append(html.escape(alert["subline"]))
    foot = "<i>%s · %s</i>" % (html.escape(alert["discovered"]), html.escape(alert["source"]))
    more, size = alert.get("more") or 0, sum(map(len, lines)) + len(foot) + 40
    for n, it in enumerate(alert["items"]):
        name = html.escape(it["name"])
        if it.get("url"):
            name = '<a href="%s">%s</a>' % (html.escape(it["url"], quote=True), name)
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
        lines.append("+ %d more" % more)
    lines.append(foot)
    return "\n".join(lines)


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

    if alert.get("company") == "Tracker" or not _to_groups(send_one):
        send_one(chat, private=True)
    return True


def telegram_video(path, caption):
    """Send an mp4 to the same place as the alerts. False without credentials."""
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    with open(path, "rb") as f:
        data = f.read()

    def send_one(cid):
        body, ctype = _multipart({"chat_id": cid, "caption": caption[:1000], "supports_streaming": "true"},
                                 {"video": (os.path.basename(path), data, "video/mp4")})
        _post("%s/bot%s/sendVideo" % (groups.API, tok), body, ctype)

    if not _to_groups(send_one):
        send_one(chat)
    return True


def discord(alert, png):
    hook = os.environ.get("DISCORD_WEBHOOK_URL")
    if not hook:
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
