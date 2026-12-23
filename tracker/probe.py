"""One-off probe run from GitHub Actions (mode=probe) to see what candidate
sources return from a runner. Prints status, size and model IDs found.
Sends nothing and saves nothing."""
import json
import os
import re
import sys
import urllib.parse
import urllib.request

from .util import extract_model_ids, http_get

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/140.0 Safari/537.36")

URLS = [
    # official blogs, feeds and release notes
    "https://openai.com/news/rss.xml",
    "https://openai.com/news/",
    "https://help.openai.com/en/articles/6825453-chatgpt-release-notes",
    "https://www.anthropic.com/news",
    "https://docs.claude.com/en/release-notes/overview",
    "https://support.claude.com/en/articles/12138966-release-notes",
    "https://blog.google/technology/ai/rss/",
    "https://deepmind.google/blog/rss.xml",
    "https://developers.googleblog.com/feeds/posts/default",
    "https://x.ai/news",
    "https://ai.meta.com/blog/",
    "https://mistral.ai/news",
    "https://api-docs.deepseek.com/",
    "https://qwenlm.github.io/blog/index.xml",
    "https://qwen.ai/research",
    "https://z.ai/blog",
    "https://www.moonshot.ai/",
    "https://www.minimax.io/news",
    "https://huggingface.co/blog/feed.xml",
    "https://github.com/anthropics/claude-code/releases.atom",
    "https://github.com/openai/codex/releases.atom",
    "https://github.com/google-gemini/gemini-cli/releases.atom",
    "https://seed.bytedance.com/en/blog",
    "https://www.perplexity.ai/changelog",
    "https://cursor.com/changelog",
]

WEB_APPS = ["https://chatgpt.com/", "https://claude.ai/", "https://claude.ai/login",
            "https://gemini.google.com/app", "https://aistudio.google.com/", "https://grok.com/",
            "https://chat.qwen.ai/", "https://www.kimi.com/", "https://chat.deepseek.com/",
            "https://www.meta.ai/", "https://www.perplexity.ai/", "https://chat.mistral.ai/chat",
            "https://chat.z.ai/", "https://copilot.microsoft.com/", "https://agent.minimax.io/",
            "https://www.doubao.com/chat/", "https://yuanbao.tencent.com/"]

EXTENSIONS = ["GitHub.copilot-chat", "anthropic.claude-code", "Google.geminicodeassist",
              "openai.chatgpt", "saoudrizwan.claude-dev", "kilocode.Kilo-Code",
              "Alibaba-Cloud.tongyi-lingma", "MarsCode.marscode-extension",
              "AmazonWebServices.amazon-q-vscode", "Tencent-Cloud.coding-copilot",
              "Google.gemini-cli-vscode-ide-companion", "qwenlm.qwen-code-vscode-ide-companion"]


def fetch(url, data=None, headers=None):
    h = {"User-Agent": BROWSER_UA, "Accept": "text/html,application/json,*/*"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, r.headers.get("Content-Type", ""), r.read()


def probe_urls(urls):
    for url in urls:
        try:
            st, ct, raw = fetch(url)
        except Exception as e:
            print("\n### %s -> ERROR %s" % (url, str(e)[:120]))
            continue
        body = raw.decode("utf-8", "replace")
        ids = sorted(extract_model_ids(body, mode="text"))
        print("\n### %s -> %s %s, %d bytes, %d ids" % (url, st, ct[:30], len(body), len(ids)))
        print("  ids:", ids[:40])
        if "json" in ct or body[:1] in "[{":
            try:
                j = json.loads(body)
                if isinstance(j, dict):
                    print("  keys:", list(j)[:12])
                    for k in ("data", "models", "items"):
                        if isinstance(j.get(k), list) and j[k]:
                            print("  %s[0]:" % k, json.dumps(j[k][0])[:300], "len", len(j[k]))
                elif isinstance(j, list) and j:
                    print("  [0]:", json.dumps(j[0])[:300], "len", len(j))
            except Exception:
                pass
        else:
            links = re.findall(r'https?://[^"\'\s<>]+\.(?:dmg|exe|zip|deb|AppImage|tar\.gz|msi|vsix)',
                               body)
            print("  downloads:", list(dict.fromkeys(links))[:8])
            print("  head:", re.sub(r"\s+", " ", body[:200]))


def probe_web_apps():
    for url in WEB_APPS:
        try:
            st, ct, raw = fetch(url)
        except Exception as e:
            print("\n### APP %s -> ERROR %s" % (url, str(e)[:120]))
            continue
        body = raw.decode("utf-8", "replace")
        srcs = re.findall(r'<script[^>]+src="([^"]+)"', body)
        srcs += re.findall(r'<link[^>]+rel="modulepreload"[^>]+href="([^"]+)"', body)
        srcs = list(dict.fromkeys(srcs))
        print("\n### APP %s -> %s, %d bytes, %d scripts" % (url, st, len(body), len(srcs)))
        print("  scripts:", srcs[:6])
        total, dm, ids, refs = 0, 0, set(), set()
        for src in srcs[:25]:
            full = urllib.parse.urljoin(url, src)
            try:
                _, _, js = fetch(full)
            except Exception as e:
                print("  ! %s %s" % (full[:90], str(e)[:60]))
                continue
            t = js.decode("utf-8", "replace")
            total += len(t)
            dm += len(re.findall(r'defaultMessage:"', t))
            ids |= extract_model_ids(t, mode="text")
            refs |= set(re.findall(r'["\'(]((?:/|\./)?(?:assets|_next/static/chunks|static/js|cdn)[^"\'()]*?\.js)["\')]', t))
        print("  js %d KB, defaultMessage %d, ids %d %s" % (total // 1024, dm, len(ids), sorted(ids)[:15]))
        print("  chunk refs inside js:", len(refs), list(refs)[:4])
        print("  head:", re.sub(r"\s+", " ", body[:160]))


def probe_marketplace():
    body = {"filters": [{"criteria": [{"filterType": 7, "value": e} for e in EXTENSIONS]}],
            "flags": 0x1 | 0x2 | 0x10 | 0x200}
    try:
        st, ct, raw = fetch(
            "https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery",
            json.dumps(body).encode(),
            {"Content-Type": "application/json", "Accept": "application/json;api-version=7.2-preview.1"})
    except Exception as e:
        print("\n### marketplace -> ERROR", e)
        return
    j = json.loads(raw)
    print("\n### marketplace ->", st)
    for ext in j["results"][0]["extensions"]:
        v = ext["versions"][0]
        files = [f["source"] for f in v.get("files", []) if "VSIXPackage" in f.get("assetType", "")]
        print("  %s.%s %s %s" % (ext["publisher"]["publisherName"], ext["extensionName"],
                                 v["version"], v.get("lastUpdated")), files[:1])


def probe_gcp():
    import os
    from .sources import gcp_billing as g
    key = os.environ.get("GOOGLE_CLOUD_API_KEY")
    if not key:
        print("no GOOGLE_CLOUD_API_KEY")
        return
    svcs = [x for x in g._pages("services", key, "services")
            if (x.get("displayName") or "").lower() in g.WANTED]
    for svc in svcs:
        skus = g._pages(svc["name"] + "/skus", key, "skus")
        print("\n### GCP %s: %d skus" % (svc["displayName"], len(skus)))
        hits = [k for k in skus if re.search(r"(?i)helium|gemini 3\.8 flash|gemini-3\.8-flash",
                                             k.get("description", ""))]
        for k in hits[:70]:
            print("  %-95s | %s | %s" % (k["description"][:95], g._price(k),
                                         (k.get("category") or {}).get("resourceGroup", "")))


def probe_channels():
    """Where do the VS Code-style apps look for updates, and is there an insider channel?"""
    import json, tarfile, urllib.request
    from .sources import apps
    def get(u):
        try:
            b = http_get(u, {"User-Agent": BROWSER_UA}, timeout=30, retries=1)
            print("  %s -> %s" % (u, b[:400].decode("utf-8", "replace").replace("\n", " ")))
        except Exception as e:
            print("  %s -> ERR %s" % (u, str(e)[:120]))
    body = apps._page("https://antigravity.google/download")
    links = sorted(set(re.findall(r'https://[^"\'\s<>]+\.(?:tar\.gz|deb|dmg|exe|zip|rpm)', body)))
    print("### antigravity links"); [print("  ", l) for l in links]
    print("  other urls:", sorted(set(re.findall(r'https://[a-z0-9.-]+(?:/[^"\'\s<>]{0,60})?', body)))[:60])
    lin = [l for l in links if "linux" in l and l.endswith(".tar.gz")]
    if lin:
        req = urllib.request.Request(lin[0], headers={"User-Agent": BROWSER_UA})
        with urllib.request.urlopen(req, timeout=300) as r, tarfile.open(fileobj=r, mode="r|gz") as tar:
            for m in tar:
                if m.name.endswith("resources/app/product.json"):
                    pj = json.load(tar.extractfile(m))
                    for k in sorted(pj):
                        v = pj[k]
                        if isinstance(v, (str, int, bool)) and len(str(v)) < 200:
                            print("  product.%s = %s" % (k, v))
                    upd = pj.get("updateUrl")
                    if upd:
                        for q in ("stable", "insider", "insiders", "next", "beta", pj.get("quality")):
                            get("%s/api/update/linux-x64/%s/latest" % (upd.rstrip("/"), q))
                    break
    print("### cursor")
    for t in ("stable", "latest", "early-access", "nightly"):
        get("https://www.cursor.com/api/download?platform=linux-x64&releaseTrack=" + t)
    print("### windsurf")
    for u in ("https://windsurf-stable.codeium.com/api/update/linux-x64/next/latest",
              "https://windsurf-next.codeium.com/api/update/linux-x64/next/latest",
              "https://windsurf-stable.codeium.com/api/update/linux-x64/insider/latest"):
        get(u)


def probe_quotas():
    """List model names in our project's Google Cloud quota lists."""
    from .sources import gcp_quotas as q
    sa = q.load_sa()
    if not sa:
        print("QUOTAS: GCP_QUOTA_SA_JSON not set")
        return
    tok = q.token(sa)
    print("QUOTAS: token ok for", sa["client_email"].split("@")[0])
    for service, label in q.SERVICES:
        try:
            infos = q.quota_infos(sa["project_id"], service, tok)
        except Exception as e:
            body = e.read()[:400] if hasattr(e, "read") else ""
            print("QUOTAS", label, "failed:", e, body)
            continue
        found = q.models_in(infos)
        dims = sorted({k for i in infos for d in i.get("dimensionsInfos") or [] for k in (d.get("dimensions") or {})})
        print("QUOTAS", label, len(infos), "quotas; dimension keys:", dims)
        print("QUOTAS", label, len(found), "models:", ", ".join(sorted(found)))
        if infos and not found:
            print("QUOTAS sample:", json.dumps(infos[0])[:600])


if __name__ == "__main__":
    if sys.argv[1:]:
        probe_urls(sys.argv[1:])
    elif os.environ.get("PROBE") == "quotas":
        probe_quotas()
    else:
        from .judge import judge
        from .util import fmt_et
        tests = [
            ("OpenRouter API", "New model on OpenRouter", [("Muse Glimmer 1.5", "$0.30 in · $1.20 out per 1M · 1M context")]),
            ("app download", "New model ID in Kilo Code 7.10.0", [("minimax-m2.1-highspeed", "Kilo Code 7.10.0")]),
            ("GitHub PRs", "Model PR · vllm-project/vllm", [("[ROCm][MiniMax-M3.1] Add amd_kernels routes for single-node TP4/TP1 serving", "#75777 · open")]),
            ("web app code", "New text in Gemini web app", [("Deferred NetJet stylesheet template has no stylesheet link.", "Gemini web app")]),
            ("SDK source", "New model ID in SDK · google-gemini/gemini-cli", [("gemini-2", "models.ts"), ("gemini-3", "models.ts")]),
            ("app download", "New model ID in Cursor 3.35.11", [("o7-2z", "Cursor 3.35.11"), ("o7-99", "Cursor 3.35.11")]),
            ("web app code", "New model ID in Kimi web app", [("kimi-k3.2-flash", "Kimi web app")]),
            ("LMArena", "New Arena checkpoint", [("muse-spark-1.3-max", "Meta · Text Arena + Code Arena · built 15 Dec 2026")]),
        ]
        for src, head, items in tests:
            a = {"source": src, "headline": head, "items": [{"name": n, "detail": d} for n, d in items]}
            print("TEST", head, items[0][0], "->", judge(a, fmt_et()))
