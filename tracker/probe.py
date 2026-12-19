"""One-off probe run from GitHub Actions (mode=probe) to see what candidate
sources return from a runner. Prints status, size and model IDs found.
Sends nothing and saves nothing."""
import json
import re
import sys
import urllib.request

from .util import extract_model_ids

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/140.0 Safari/537.36")

URLS = [
    # official docs
    "https://ai.google.dev/gemini-api/docs/models",
    "https://ai.google.dev/gemini-api/docs/changelog",
    "https://cloud.google.com/vertex-ai/generative-ai/docs/models",
    "https://docs.claude.com/en/docs/about-claude/models/overview",
    "https://platform.openai.com/docs/models",
    "https://docs.x.ai/docs/models",
    "https://docs.mistral.ai/getting-started/models/models_overview/",
    "https://api-docs.deepseek.com/quick_start/pricing",
    "https://docs.aws.amazon.com/bedrock/latest/userguide/models-supported.html",
    "https://learn.microsoft.com/en-us/azure/ai-foundry/foundry-models/concepts/models-sold-directly-by-azure",
    "https://console.groq.com/docs/models",
    "https://inference-docs.cerebras.ai/models/overview",
    "https://docs.perplexity.ai/getting-started/models",
    "https://docs.cohere.com/docs/models",
    # Chinese platforms
    "https://help.aliyun.com/zh/model-studio/models",
    "https://help.aliyun.com/zh/model-studio/newly-released-models",
    "https://www.volcengine.com/docs/82379/1330310",
    "https://docs.bigmodel.cn/cn/guide/start/model-overview",
    "https://open.bigmodel.cn/pricing",
    "https://platform.moonshot.cn/docs/pricing/chat",
    "https://platform.minimaxi.com/document/Models",
    "https://platform.stepfun.com/docs/llm/modeloverview",
    "https://cloud.tencent.com/document/product/1729/104753",
    "https://cloud.baidu.com/doc/qianfan-docs/s/7m95lyy43",
    "https://siliconflow.cn/models",
    # public model catalogs
    "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json",
    "https://ai-gateway.vercel.sh/v1/models",
    "https://router.huggingface.co/v1/models",
    "https://api.deepinfra.com/models/list",
    "https://llm.chutes.ai/v1/models",
    "https://api.novita.ai/v3/openai/models",
    "https://models.github.ai/catalog/models",
    "https://integrate.api.nvidia.com/v1/models",
    "https://api.sambanova.ai/v1/models",
    "https://api.featherless.ai/v1/models",
    "https://ollama.com/search?o=newest",
    # leaderboards
    "https://artificialanalysis.ai/leaderboards/models",
    "https://artificialanalysis.ai/text-to-image/arena",
    "https://www.designarena.ai/",
    "https://www.designarena.ai/leaderboard",
    "https://yupp.ai/leaderboard",
    "https://lmarena.ai/?mode=direct&chat-modality=image",
    "https://lmarena.ai/?mode=direct&chat-modality=video",
    "https://lmarena.ai/?mode=direct&chat-modality=search",
    # desktop app update feeds
    "https://persistent.oaistatic.com/sidekick/public/sparkle_public_appcast.xml",
    "https://claude.ai/download",
    "https://www.cursor.com/api/download?platform=linux-x64&releaseTrack=stable",
    "https://antigravity.google/download",
    "https://windsurf-stable.codeium.com/api/update/linux-x64/stable/latest",
    "https://www.trae.ai/download",
    "https://kiro.dev/downloads/",
    "https://open-vsx.org/api/anthropic/claude-code/latest",
    "https://open-vsx.org/api/google/geminicodeassist/latest",
    "https://open-vsx.org/api/openai/chatgpt/latest",
]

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


if __name__ == "__main__":
    if sys.argv[1:]:
        probe_urls(sys.argv[1:])
    else:
        probe_urls(URLS)
        probe_marketplace()
