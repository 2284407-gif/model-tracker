"""Desktop apps and VS Code extensions: every new version is downloaded once
and scanned for model IDs (bundled JavaScript as text, programs as binary).

Apps whose download link cannot be found are skipped with a warning.
"""
import gzip
import json
import os
import re
import shutil
import tarfile
import tempfile
import time
import urllib.request
import zipfile

from .. import config, features
from ..util import BROWSER_UA, http_get, scan_stream

NAME = "apps"
TEXT_EXT = (".js", ".mjs", ".cjs", ".json", ".asar", ".html", ".txt", ".yaml", ".yml", ".md")
CHUNK = 8 * 1024 * 1024
MAX_DOWNLOAD = 2 * 1024 ** 3
# Downloads stop for this run after this many seconds; the rest wait for the next run.
TIME_BUDGET = 6 * 60
# Raise this to re-scan every app once (to build the feature-string lists).
FEATURES_VERSION = 3
RETRIES = 100  # runs to wait for an AI model (about 10 hours) before sending raw names
MARKETPLACE = "https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery"


# ---------- finding the latest version of each app ----------

def _page(url):
    return http_get(url, {"User-Agent": BROWSER_UA}, timeout=30, retries=2).decode("utf-8", "replace")


def _cursor():
    # "latest" is Cursor's early-access track; it is never behind stable. It only gives an
    # AppImage (a compressed binary that scans badly), so use the .deb of the same build.
    j = json.loads(_page("https://www.cursor.com/api/download?platform=linux-x64&releaseTrack=latest"))
    deb = j.get("debUrl")
    if not deb and j.get("commitSha"):
        deb = ("https://downloads.cursor.com/production/%s/linux/x64/deb/amd64/deb/cursor_%s_amd64.deb"
               % (j["commitSha"], j["version"]))
    return "Cursor", j["version"], deb or j["downloadUrl"]


def _windsurf():
    j = json.loads(_page("https://windsurf-stable.codeium.com/api/update/linux-x64/stable/latest"))
    return "Windsurf", j.get("windsurfVersion") or j.get("productVersion") or j["version"], j["url"]


def _windsurf_next():
    j = json.loads(_page("https://windsurf-next.codeium.com/api/update/linux-x64/next/latest"))
    ver = re.search(r"-linux-x64-([^/]+?)\.tar\.gz", j["url"])
    return "Windsurf Next", ver.group(1) if ver else j["version"], j["url"]


def _antigravity_link(kind):
    body = _page("https://antigravity.google/download")
    links = [l for l in re.findall(r'https://[^"\'\s<>]+linux-x64/[^"\'\s<>]+\.(?:tar\.gz|deb)', body)
             if kind in l]
    if not links:
        raise RuntimeError("no Linux download link on the page")
    m = re.search(r"/(\d+\.\d+\.\d+[^/]*)/", links[0])
    return (m.group(1) if m else links[0]), links[0]


def _antigravity():
    ver, url = _antigravity_link("/antigravity-hub/")
    return "Antigravity", ver, url


def _antigravity_ide():
    ver, url = _antigravity_link("/antigravity/")
    return "Antigravity IDE", ver, url


def _antigravity_cli():
    """The terminal version (agy). It gets some features the desktop app does not have."""
    try:
        url = json.loads(_page("https://antigravity-cli-auto-updater-974169037036.us-central1.run.app"
                               "/manifests/linux_amd64.json"))["url"]
        return "Antigravity CLI", re.search(r"/antigravity-cli/([^/]+)/", url).group(1), url
    except Exception:  # Homebrew's copy of the version, a little behind
        body = _page("https://raw.githubusercontent.com/Homebrew/homebrew-cask/HEAD/Casks/a/antigravity-cli.rb")
        ver = re.search(r'version "([\d.]+),(\d+)"', body)
        ver = "%s-%s" % ver.groups()
        return "Antigravity CLI", ver, ("https://storage.googleapis.com/antigravity-public/antigravity-cli/"
                                        "%s/linux-x64/cli_linux_x64.tar.gz" % ver)


def _kiro():
    body = _page("https://kiro.dev/downloads/")
    links = re.findall(r'https://prod\.download\.desktop\.kiro\.dev/[^"\'\s<>]+linux[^"\'\s<>]+\.(?:tar\.gz|deb)',
                       body)
    if not links:
        raise RuntimeError("no Linux download link on the page")
    m = re.search(r"/(\d+\.\d+\.\d+)/", links[0])
    return "Kiro", m.group(1) if m else links[0], links[0]


def _chatgpt_mac():
    xml = _page("https://persistent.oaistatic.com/sidekick/public/sparkle_public_appcast.xml")
    url = re.search(r'<enclosure[^>]+url="([^"]+)"', xml).group(1)
    ver = re.search(r"shortVersionString[>=\"]+([^<\"]+)", xml)
    return "ChatGPT for Mac", ver.group(1) if ver else url, url


RESOLVERS = {"cursor": _cursor, "windsurf": _windsurf, "windsurf-next": _windsurf_next,
             "antigravity": _antigravity, "antigravity-ide": _antigravity_ide,
             "antigravity-cli": _antigravity_cli,
             "kiro": _kiro, "chatgpt-mac": _chatgpt_mac}


def _extensions():
    body = {"filters": [{"criteria": [{"filterType": 7, "value": e} for e in config.VSCODE_EXTENSIONS]}],
            "flags": 0x1 | 0x2 | 0x10 | 0x200}
    req = urllib.request.Request(MARKETPLACE, data=json.dumps(body).encode(), headers={
        "User-Agent": BROWSER_UA, "Content-Type": "application/json",
        "Accept": "application/json;api-version=7.2-preview.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.loads(r.read())
    out = {}
    for ext in res["results"][0]["extensions"]:
        key = "%s.%s" % (ext["publisher"]["publisherName"], ext["extensionName"])
        versions = ext.get("versions") or []
        if not versions:
            continue
        latest = [v for v in versions if v["version"] == versions[0]["version"]]
        pick = next((v for v in latest if v.get("targetPlatform") in (None, "linux-x64", "universal")),
                    latest[0])
        url = next((f["source"] for f in pick.get("files", [])
                    if f.get("assetType", "").endswith("VSIXPackage")), None)
        if url:
            out[key] = (ext.get("displayName") or key, pick["version"], url)
    return out


# ---------- downloading and scanning ----------

def _download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
    size = 0
    with urllib.request.urlopen(req, timeout=900) as r, open(path, "wb") as f:
        while True:
            block = r.read(CHUNK)
            if not block:
                break
            size += len(block)
            if size > MAX_DOWNLOAD:
                raise RuntimeError("download larger than 2 GB")
            f.write(block)
    with open(path, "rb") as f:
        head = f.read(2)
    if head == b"\x1f\x8b" and not url.endswith((".tar.gz", ".tgz")):
        # the extension CDN sometimes serves the .vsix gzip-compressed
        with gzip.open(path, "rb") as src, open(path + ".raw", "wb") as dst:
            shutil.copyfileobj(src, dst)
        os.replace(path + ".raw", path)


class _Tee:
    """Passes reads through and collects feature strings from them on the way."""
    def __init__(self, f, feats, extract):
        self.f, self.feats, self.extract, self.tail = f, feats, extract, b""

    def read(self, n=-1):
        data = self.f.read(n)
        if data:
            self.extract(self.tail + data, self.feats)
            self.tail = data[-200:]
        return data


_FEATS = None  # set of feature strings for the app being scanned


def _scan_stream(name, size, fileobj, found):
    is_text = name.lower().endswith(TEXT_EXT)
    if not is_text and size < 1_000_000:
        return  # icons, small assets
    if _FEATS is not None:
        fileobj = _Tee(fileobj, _FEATS, features.extract if is_text else features.extract_binary)
    scan_stream(fileobj, "text" if is_text else "binary", found, CHUNK)


def _scan_tar(fileobj, mode, found):
    with tarfile.open(fileobj=fileobj, mode=mode) as tar:
        for m in tar:
            if m.isfile():
                f = tar.extractfile(m)
                if f:
                    _scan_stream(m.name, m.size, f, found)


def _scan_deb(path, found):
    with open(path, "rb") as f:
        if f.read(8) != b"!<arch>\n":
            raise RuntimeError("not a .deb archive")
        while True:
            hdr = f.read(60)
            if len(hdr) < 60:
                break
            name = hdr[:16].decode().strip().rstrip("/")
            size = int(hdr[48:58].decode().strip())
            start = f.tell()
            if name.startswith("data.tar"):
                if name.endswith(".zst"):
                    import zstandard
                    stream = zstandard.ZstdDecompressor().stream_reader(f)
                    _scan_tar(stream, "r|", found)
                else:
                    comp = {"xz": "xz", "gz": "gz", "bz2": "bz2"}.get(name.rsplit(".", 1)[-1], "")
                    _scan_tar(f, "r|" + comp, found)
                return
            f.seek(start + size + (size & 1))
    raise RuntimeError("no data.tar in .deb")


def _scan_file(path, url, found):
    with open(path, "rb") as f:
        head = f.read(4)
    if head.startswith(b"PK"):
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if not info.is_dir():
                    with z.open(info) as f:
                        _scan_stream(info.filename, info.file_size, f, found)
    elif head.startswith(b"!<ar"):
        _scan_deb(path, found)
    elif head[:2] == b"\x1f\x8b":
        with open(path, "rb") as f:
            _scan_tar(f, "r|gz", found)
    else:
        with open(path, "rb") as f:
            _scan_stream(url, os.path.getsize(path), f, found)


def scan_url(url, feats=None):
    global _FEATS
    _FEATS = feats
    found = set()
    tmp = tempfile.mkdtemp(prefix="tracker-")
    try:
        path = os.path.join(tmp, "pkg")
        _download(url, path)
        _scan_file(path, url, found)
    finally:
        _FEATS = None
        shutil.rmtree(tmp, ignore_errors=True)
    return found


# ---------- source ----------

ORG = {"antigravity": "Google", "antigravity-ide": "Google", "antigravity-cli": "Google", "windsurf-next": "Windsurf", "chatgpt-mac": "OpenAI", "cursor": "Cursor", "windsurf": "Windsurf"}


# Apps whose new features always go out, whatever the judge says. Gemini has already
# picked them from the code; for the smaller apps the judge has the last word.
MAJOR = {"cursor", "windsurf", "antigravity", "antigravity-ide", "antigravity-cli", "chatgpt-mac",
         "anthropic.claude-code", "openai.chatgpt", "GitHub.copilot-chat", "Google.geminicodeassist"}


def _feature_items(cur, key, label, old_ver, ver, url, feats, rules_changed=False):
    """Compare this version's feature strings with the last version's and add alert items."""
    if not feats:
        return  # nothing readable (e.g. a compressed binary): keep the last list
    before = features.load(key)
    features.save(key, feats)
    if not before or not old_ver or old_ver == ver:
        return  # first scan of this app, or a re-scan: baseline only
    added = feats - before
    if rules_changed:  # the last list was made without sentences and Go field names
        added = {s for s in added if features.in_old_rules(s)}
    print("  %s: %d new feature strings" % (label, len(added)))
    if not added:
        return
    _report(cur, {"key": key, "label": label, "old": old_ver, "ver": ver, "url": url,
                  "added": features.rank(added)[:700], "tries": 0})


def _report(cur, job):
    """Alert items for the new strings of one version. If no AI model answers (busy, or the
    free quota is used up), the job is kept and tried again on later runs."""
    key, label, ver = job["key"], job["label"], job["ver"]
    found = features.bullets(label, job["old"], ver, set(job["added"]), last_try=job["tries"] >= RETRIES)
    if found is None:
        print("  %s %s: no AI model answered, trying again next run" % (label, ver))
        cur["_pending:" + key] = {"id": ver, "silent": True, "group": key,
                                  "job": dict(job, tries=job["tries"] + 1)}
        return
    for n, (name, detail) in enumerate(found):
        cur["_feat:%s:%s:%d" % (key, ver, n)] = {
            "id": "feat:%s:%s:%d" % (key, ver, n), "name": name, "detail": detail, "url": job["url"],
            "group": key, "org": ORG.get(key, key + " " + label), "always": True,
            "must_send": key in MAJOR or detail == features.RAW,
            "title": "New %s features" % label,
            "subline": "Version: %s → %s" % (job["old"].split("-")[0], ver.split("-")[0])}


def replay(key, hidden):
    """The items this version would have given if the last one had nothing matching `hidden`."""
    label, ver, url = RESOLVERS[key]()
    feats, cur = set(), {}
    scan_url(url, feats)
    rx = re.compile(hidden)
    added = {s for s in feats if rx.search(s)}
    print("  replay %s %s: %d strings match" % (label, ver, len(added)))
    _report(cur, {"key": key, "label": label, "old": "", "ver": ver, "url": url,
                  "added": features.rank(added)[:700], "tries": RETRIES})
    return [dict(v, subline="Version: " + ver.split("-")[0]) for v in cur.values() if not v.get("silent")]


def collect(prev):
    prev = prev or {}
    cur, errors, targets = {}, [], []
    for app in config.DESKTOP_APPS:
        try:
            label, ver, url = RESOLVERS[app]()
            targets.append((app, label, ver, url))
        except Exception as e:
            errors.append("%s: %s" % (app, str(e)[:80]))
    try:
        for key, (label, ver, url) in _extensions().items():
            targets.append((key, label, ver, url))
    except Exception as e:
        errors.append("marketplace: %s" % str(e)[:80])

    for k, v in prev.items():
        if k.startswith("_pending:") and v.get("job"):
            cur[k] = {"id": v["id"], "silent": True, "group": v["group"]}  # done, unless put back
            _report(cur, v["job"])
    start, postponed = time.time(), []
    for key, label, ver, url in targets:
        vkey = "_version:" + key
        old = prev.get(vkey, {})
        if (old.get("id") == ver and old.get("fv") == FEATURES_VERSION) or (
                old.get("ver") == ver and old.get("tries", 0) >= 3):
            for k, v in prev.items():
                if k == vkey or k.startswith(key + ":"):
                    cur[k] = v
            continue
        if time.time() - start > TIME_BUDGET:
            postponed.append(label)
            for k, v in prev.items():
                if k == vkey or k.startswith(key + ":"):
                    cur[k] = v
            continue
        t0 = time.time()
        feats = set()
        try:
            ids = scan_url(url, feats)
        except Exception as e:
            errors.append("%s %s: %s" % (key, ver, str(e)[:80]))
            tries = old.get("tries", 0) + 1 if old.get("ver") == ver else 1
            # give up on this version after 3 failed downloads (they can be large)
            cur[vkey] = {"id": old.get("id"), "ver": ver, "tries": tries, "silent": True, "group": key}
            continue
        print("  scanned %s %s: %d model IDs, %d feature strings in %ds"
              % (label, ver, len(ids), len(feats), time.time() - t0))
        cur[vkey] = {"id": ver, "fv": FEATURES_VERSION, "silent": True, "group": key}
        _feature_items(cur, key, label, old.get("id"), ver, url, feats,
                       rules_changed=old.get("fv") != FEATURES_VERSION)
        for mid in ids:
            cur["%s:%s" % (key, mid)] = {
                "id": mid,
                "name": mid,
                "detail": "%s %s" % (label, ver),
                "url": url,
                "group": key,
                "title": "New model ID in %s %s" % (label, ver),
            }
    if postponed:
        print("  time budget used, next run scans:", ", ".join(postponed))
    if errors:
        print("  app warnings:", "; ".join(errors))
    if not cur:
        raise RuntimeError("; ".join(errors) or "no apps scanned")
    return cur
