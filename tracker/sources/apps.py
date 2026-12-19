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

from .. import config
from ..util import BROWSER_UA, extract_model_ids, http_get

NAME = "apps"
TEXT_EXT = (".js", ".mjs", ".cjs", ".json", ".asar", ".html", ".txt", ".yaml", ".yml", ".md")
CHUNK = 8 * 1024 * 1024
MAX_DOWNLOAD = 2 * 1024 ** 3
# Downloads stop for this run after this many seconds; the rest wait for the next run.
TIME_BUDGET = 6 * 60
MARKETPLACE = "https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery"


# ---------- finding the latest version of each app ----------

def _page(url):
    return http_get(url, {"User-Agent": BROWSER_UA}, timeout=30, retries=2).decode("utf-8", "replace")


def _cursor():
    j = json.loads(_page("https://www.cursor.com/api/download?platform=linux-x64&releaseTrack=stable"))
    return "Cursor", j["version"], j.get("debUrl") or j["downloadUrl"]


def _windsurf():
    j = json.loads(_page("https://windsurf-stable.codeium.com/api/update/linux-x64/stable/latest"))
    return "Windsurf", j.get("windsurfVersion") or j.get("productVersion") or j["version"], j["url"]


def _antigravity():
    body = _page("https://antigravity.google/download")
    links = re.findall(r'https://[^"\'\s<>]+linux[^"\'\s<>]+\.(?:tar\.gz|deb)', body)
    if not links:
        raise RuntimeError("no Linux download link on the page")
    m = re.search(r"/(\d+\.\d+\.\d+[^/]*)/", links[0])
    return "Antigravity", m.group(1) if m else links[0], links[0]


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


RESOLVERS = {"cursor": _cursor, "windsurf": _windsurf, "antigravity": _antigravity,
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


def _scan_stream(name, size, fileobj, found):
    is_text = name.lower().endswith(TEXT_EXT)
    if not is_text and size < 1_000_000:
        return  # icons, small assets
    mode = "text" if is_text else "binary"
    tail = ""
    while True:
        block = fileobj.read(CHUNK)
        if not block:
            break
        text = tail + block.decode("latin-1")
        found |= extract_model_ids(text, mode=mode)
        tail = text[-96:]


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


def scan_url(url):
    found = set()
    tmp = tempfile.mkdtemp(prefix="tracker-")
    try:
        path = os.path.join(tmp, "pkg")
        _download(url, path)
        _scan_file(path, url, found)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return found


# ---------- source ----------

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

    start, postponed = time.time(), []
    for key, label, ver, url in targets:
        vkey = "_version:" + key
        old = prev.get(vkey, {})
        if old.get("id") == ver or (old.get("ver") == ver and old.get("tries", 0) >= 3):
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
        try:
            ids = scan_url(url)
        except Exception as e:
            errors.append("%s %s: %s" % (key, ver, str(e)[:80]))
            tries = old.get("tries", 0) + 1 if old.get("ver") == ver else 1
            # give up on this version after 3 failed downloads (they can be large)
            cur[vkey] = {"id": old.get("id"), "ver": ver, "tries": tries, "silent": True, "group": key}
            continue
        print("  scanned %s %s: %d model IDs in %ds" % (label, ver, len(ids), time.time() - t0))
        cur[vkey] = {"id": ver, "silent": True, "group": key}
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
