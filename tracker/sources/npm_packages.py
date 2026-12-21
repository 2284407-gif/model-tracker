"""Scan each new version of AI CLI and SDK packages on npm for model IDs.

When the package ships a native build as an optional dependency (Codex,
Claude Code), the linux-x64 build is scanned as well, since that is where the
model list lives.
"""
import tarfile
import urllib.request

from .. import config
from ..util import UA, get_json, http_get, scan_stream

NAME = "npm_packages"

TEXT_EXT = (".js", ".mjs", ".cjs", ".json", ".ts", ".md", ".txt", ".yaml", ".yml")
CHUNK = 8 * 1024 * 1024


def _meta(name, ver="latest"):
    return get_json("https://registry.npmjs.org/%s/%s" % (name, ver))


def _scan_tarball(url, binary):
    found = set()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=600) as resp:
        with tarfile.open(fileobj=resp, mode="r|gz") as tar:
            for member in tar:
                if not member.isfile():
                    continue
                name = member.name.lower()
                if not binary and not name.endswith(TEXT_EXT):
                    continue
                if binary and not name.endswith(TEXT_EXT) and member.size < 1_000_000:
                    continue  # skip small non-text files (icons etc.)
                f = tar.extractfile(member)
                if f is None:
                    continue
                is_text = name.endswith(TEXT_EXT)
                scan_stream(f, "text" if is_text else "binary", found, CHUNK)
    return found


def _native_build(meta):
    for dep, spec in (meta.get("optionalDependencies") or {}).items():
        if not dep.endswith("-linux-x64"):
            continue
        if spec.startswith("npm:"):
            name, _, ver = spec[4:].rpartition("@")
            return name, ver
        return dep, spec
    return None


def _vt(ver):
    return tuple(int(x) for x in ver.split("."))


def _bump(ver, n):
    parts = ver.split(".")
    parts[-1] = str(int(parts[-1]) + n)
    return ".".join(parts)


def _scan_binary(url):
    found = set()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=600) as resp:
        scan_stream(resp, "binary", found, CHUNK)
    return found


def _staged(pkg, base, npm_ver, prev, cur, errors):
    """The newest build in the release bucket that npm does not have yet."""
    vkey = "_staged:" + pkg
    try:
        latest = http_get(base + "/latest", timeout=30).decode().strip()
        _vt(latest)
    except Exception as e:
        errors.append("%s staged latest: %s" % (pkg, e))
        latest = npm_ver
    top = max(npm_ver, latest, key=_vt)
    staged = latest if _vt(latest) > _vt(npm_ver) else None
    for n in range(1, 4):  # builds staged ahead of "latest"; small 404s otherwise
        ver = _bump(top, n)
        try:
            get_json("%s/%s/manifest.json" % (base, ver), timeout=30)
            staged = ver
        except Exception:
            pass
    if not staged:
        return
    cur[vkey] = {"id": staged, "silent": True}
    if prev.get(vkey, {}).get("id") == staged:
        return  # already scanned; its IDs are kept under pkg: by the caller
    try:
        ids = _scan_binary("%s/%s/linux-x64/claude" % (base, staged))
    except Exception as e:
        errors.append("%s staged %s: %s" % (pkg, staged, e))
        cur.pop(vkey, None)  # retry next run
        return
    for mid in ids:
        cur.setdefault("%s:%s" % (pkg, mid), {
            "id": mid,
            "name": mid,
            "detail": "%s %s (staged, not on npm yet)" % (pkg, staged),
            "url": "%s/%s/manifest.json" % (base, staged),
            "group": pkg,
            "title": "New model ID in %s %s (staged build)" % (pkg, staged),
        })


def collect(prev):
    prev = prev or {}
    cur, errors = {}, []
    for pkg in config.NPM_PACKAGES:
        try:
            meta = _meta(pkg)
        except Exception as e:
            errors.append("%s: %s" % (pkg, e))
            continue
        ver = meta["version"]
        vkey = "_version:" + pkg
        cur[vkey] = {"id": ver, "silent": True}
        if pkg in config.STAGED_BUILDS:
            _staged(pkg, config.STAGED_BUILDS[pkg], ver, prev, cur, errors)
        if prev.get(vkey, {}).get("id") == ver:
            # unchanged version: keep the previous scan without downloading again
            for k, v in prev.items():
                if k.startswith(pkg + ":"):
                    cur.setdefault(k, v)
            continue
        try:
            ids = _scan_tarball(meta["dist"]["tarball"], binary=False)
            native = _native_build(meta)
            if native:
                nmeta = _meta(*native)
                ids |= _scan_tarball(nmeta["dist"]["tarball"], binary=True)
        except Exception as e:
            errors.append("%s %s: %s" % (pkg, ver, e))
            cur.pop(vkey, None)  # retry next run
            continue
        for mid in ids:
            cur.setdefault("%s:%s" % (pkg, mid), {}).update({
                "id": mid,
                "name": mid,
                "detail": "%s %s" % (pkg, ver),
                "url": "https://www.npmjs.com/package/%s/v/%s" % (pkg, ver),
                "group": pkg,
                "title": "New model ID in %s %s" % (pkg, ver),
            })
    if errors and not cur:
        raise RuntimeError("; ".join(errors))
    if errors:
        print("  npm warnings:", "; ".join(errors))
    return cur
