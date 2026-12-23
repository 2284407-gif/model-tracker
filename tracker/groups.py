"""Find the Telegram group the owner put the bot in, so alerts go there.

Only the owner (the person behind TELEGRAM_CHAT_ID) can connect a group: by adding the
bot to it, or by sending /here in it. /stop, or removing the bot, disconnects it.
Anyone else adding the bot to their own group gets nothing.

Connected groups live in state/_groups.json, in the private Actions cache. The run log
is public, so it never shows a group's name or id.
"""
import json
import os
import re
import urllib.error
import urllib.request

from .util import UA

API = "https://api.telegram.org"
PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state", "_groups.json")
HELLO = "hi! new model alerts will show up here from now on 👋"
_IN = ("member", "administrator")
_GROUP = ("group", "supergroup")


def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            d = json.load(f)
        return {"offset": int(d.get("offset", 0)), "chats": [int(c) for c in d.get("chats", [])],
                "menu": bool(d.get("menu"))}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"offset": 0, "chats": [], "menu": False}


def _save(d):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, PATH)


def connected():
    return _load()["chats"]


def move(old, new):
    """A group that became a supergroup has a new id."""
    d = _load()
    if old in d["chats"]:
        d["chats"] = list(dict.fromkeys(new if c == old else c for c in d["chats"]))
        _save(d)


def _call(tok, method, params):
    req = urllib.request.Request("%s/bot%s/%s" % (API, tok, method), data=json.dumps(params).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["result"]


def _apply(chats, up, owner):
    """Update the list of connected group ids from one Telegram update."""
    def add(cid):
        if cid not in chats:
            chats.append(cid)

    def drop(cid):
        if cid in chats:
            chats.remove(cid)

    member = up.get("my_chat_member")
    if member:
        chat, by_owner = member["chat"], member.get("from", {}).get("id") == owner
        if chat.get("type") in _GROUP:
            now = member["new_chat_member"]["status"]
            before = member.get("old_chat_member", {}).get("status")
            if now in ("left", "kicked"):
                drop(chat["id"])
            elif now in _IN and before not in _IN and by_owner:
                add(chat["id"])
        return
    msg = up.get("message")
    if not msg or msg["chat"].get("type") not in _GROUP:
        return
    cid = msg["chat"]["id"]
    if msg.get("migrate_to_chat_id") and cid in chats:
        drop(cid)
        add(msg["migrate_to_chat_id"])
    elif msg.get("from", {}).get("id") == owner and not msg.get("sender_chat"):
        cmd = re.match(r"/(here|stop)(?:@\w+)?(?:\s|$)", msg.get("text") or "")
        if cmd:
            (add if cmd.group(1) == "here" else drop)(cid)


def sync():
    """Read what happened since the last run. Never raises: alerts matter more."""
    tok, owner = os.environ.get("TELEGRAM_BOT_TOKEN"), (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if not (tok and owner.isdigit()):  # a channel or group id has no owner to check against
        return
    try:
        d = _load()
        before = list(d["chats"])
        for _ in range(20):
            ups = _call(tok, "getUpdates", {"offset": d["offset"], "timeout": 0, "limit": 100,
                                            "allowed_updates": ["message", "my_chat_member"]})
            for up in ups:
                d["offset"] = up["update_id"] + 1
                try:
                    _apply(d["chats"], up, int(owner))
                except (KeyError, TypeError, AttributeError):
                    pass  # an update of a shape we do not know
            _save(d)  # before the next call, which makes Telegram forget these
            if not ups:
                break
        print("groups: %d connected" % len(d["chats"]))
        for cid in [c for c in d["chats"] if c not in before]:
            try:
                _call(tok, "sendMessage", {"chat_id": cid, "text": HELLO})
                print("groups: said hello in a new group")
            except Exception as e:
                print("  ! hello in a new group failed:", type(e).__name__, getattr(e, "code", ""))
        if not d["menu"]:
            _call(tok, "setMyCommands", {"commands": [
                {"command": "here", "description": "Send alerts to this group"},
                {"command": "stop", "description": "Stop alerts in this group"}],
                "scope": {"type": "all_group_chats"}})
            d["menu"] = True
            _save(d)
    except Exception as e:
        print("  ! groups check failed:", type(e).__name__, getattr(e, "code", ""))
