"""Model names in Google Cloud quota lists (Vertex AI and the Gemini API).

A new model often gets a quota entry (per-model request or token limits) before
it is announced. The Cloud Quotas API lists every quota of a service for our
own project, with the model as one of its dimensions.

Needs GCP_QUOTA_SA_JSON: the JSON key of a service account that has the
"Cloud Quotas Viewer" role in that project. The key is only used to get a
short-lived read token from Google; it is never printed or saved.
"""
import base64
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from ..util import UA

NAME = "gcp_quotas"
SERVICES = [("aiplatform.googleapis.com", "Vertex AI"),
            ("generativelanguage.googleapis.com", "Gemini API")]
# dimension keys that hold a model name
MODEL_DIMS = ("base_model", "model", "model_id", "base_model_id")
SCOPE = "https://www.googleapis.com/auth/cloud-platform"


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


def _post_form(url, fields):
    data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def token(sa):
    """Exchange the service-account key for an access token (RS256 JWT, signed with openssl)."""
    now = int(time.time())
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"iss": sa["client_email"], "scope": SCOPE, "aud": sa["token_uri"],
                            "iat": now, "exp": now + 3600}).encode())
    unsigned = head + b"." + body
    with tempfile.NamedTemporaryFile("w", delete=False) as f:
        os.chmod(f.name, 0o600)
        f.write(sa["private_key"])
        path = f.name
    try:
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", path], input=unsigned,
                             capture_output=True, check=True).stdout
    finally:
        os.unlink(path)
    jwt = (unsigned + b"." + _b64(sig)).decode()
    return _post_form(sa["token_uri"], {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                        "assertion": jwt})["access_token"]


def _get(url, tok):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok, "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def quota_infos(project, service, tok):
    base = ("https://cloudquotas.googleapis.com/v1/projects/%s/locations/global/services/%s/quotaInfos"
            % (project, service))
    out, page = [], ""
    for _ in range(50):
        data = _get(base + "?pageSize=1000" + ("&pageToken=" + urllib.parse.quote(page) if page else ""), tok)
        out += data.get("quotaInfos", [])
        page = data.get("nextPageToken")
        if not page:
            break
    return out


def models_in(infos):
    """model name -> set of quota metrics it appears in."""
    found = {}
    for q in infos:
        metric = q.get("metric") or q.get("quotaId") or ""
        for d in q.get("dimensionsInfos") or []:
            dims = d.get("dimensions") or {}
            for k in MODEL_DIMS:
                v = (dims.get(k) or "").strip()
                if v and re.search(r"[a-z]", v, re.I):
                    found.setdefault(v, set()).add(metric)
    return found


def _nice(mid):
    """gemini-4-neon-2-qcd -> Gemini 4 Neon 2 Qcd"""
    return " ".join(w.upper() if w in ("gpt", "glm", "tts", "oss") else w.capitalize()
                    for w in re.split(r"[-_]", mid) if w)


def load_sa():
    raw = os.environ.get("GCP_QUOTA_SA_JSON")
    if not raw:
        return None
    return json.loads(raw)


def collect(prev):
    sa = load_sa()
    if not sa:
        return {}
    tok = token(sa)
    project = sa["project_id"]
    cur = {}
    for service, label in SERVICES:
        try:
            infos = quota_infos(project, service, tok)
        except urllib.error.HTTPError as e:
            print("  %s: HTTP %s %s" % (label, e.code, e.read()[:300]))
            continue
        found = models_in(infos)
        print("  %s: %d quotas, %d model names" % (label, len(infos), len(found)))
        for mid in sorted(found):
            cur["%s/%s" % (service, mid.lower())] = {
                "id": mid.lower(), "name": mid, "group": label,
                "detail": "%s · %s quotas" % (_nice(mid), label),
                "url": "", "title": "New model in Google Cloud quotas",
            }
    return cur
