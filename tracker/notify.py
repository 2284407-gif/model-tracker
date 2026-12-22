"""Send alerts to Telegram and/or Discord. Without credentials it only prints."""
import html
import json
import os
import uuid
import urllib.request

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


def _caption(alert):
    lines = ["<b>%s</b>" % html.escape(alert["headline"])]
    if alert.get("verdict"):
        lines.insert(0, html.escape(alert["verdict"]))
    if alert.get("subline"):
        lines.append(html.escape(alert["subline"]))
    for it in alert["items"]:
        name = html.escape(it["name"])
        if it.get("url"):
            name = '<a href="%s">%s</a>' % (html.escape(it["url"], quote=True), name)
        lines.append("• " + name + (("\n   <code>%s</code>" % html.escape(it["detail"]))
                                    if it.get("detail") else ""))
    if alert.get("more"):
        lines.append("+ %d more" % alert["more"])
    lines.append("<i>%s · %s</i>" % (html.escape(alert["discovered"]), html.escape(alert["source"])))
    text = "\n".join(lines)
    return text if len(text) <= 1000 else text[:990] + "…"


def telegram(alert, png):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    base = "https://api.telegram.org/bot%s/" % tok
    cap = _caption(alert)
    if png:
        body, ctype = _multipart({"chat_id": chat, "caption": cap, "parse_mode": "HTML"},
                                 {"photo": ("card.png", png, "image/png")})
        _post(base + "sendPhoto", body, ctype)
    else:
        body = json.dumps({"chat_id": chat, "text": cap, "parse_mode": "HTML",
                           "disable_web_page_preview": True}).encode()
        _post(base + "sendMessage", body, "application/json")
    return True


def telegram_video(path, caption):
    """Send an mp4 to the Telegram chat. False without credentials."""
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    with open(path, "rb") as f:
        data = f.read()
    body, ctype = _multipart({"chat_id": chat, "caption": caption[:1000], "supports_streaming": "true"},
                             {"video": (os.path.basename(path), data, "video/mp4")})
    _post("https://api.telegram.org/bot%s/sendVideo" % tok, body, ctype)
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
