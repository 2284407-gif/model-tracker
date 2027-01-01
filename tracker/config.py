"""What to watch. Edit these lists to add or remove targets."""

# Hugging Face organisations: every new public model repo is reported.
HF_ORGS = [
    # US and Europe
    "openai", "google", "meta-models", "meta-llama", "facebook", "microsoft", "nvidia",
    "apple", "amazon", "xai-org", "mistralai", "ibm-granite", "allenai", "CohereLabs",
    "ai21labs", "LiquidAI", "PrimeIntellect", "HuggingFaceTB", "NousResearch", "arcee-ai",
    "deepcogito", "EssentialAI", "RekaAI", "Salesforce", "ServiceNow-AI", "Snowflake",
    "perplexity-ai", "inceptionlabs", "Zyphra", "tiiuae", "swiss-ai", "jinaai",
    # China
    "Qwen", "deepseek-ai", "zai-org", "moonshotai", "MiniMaxAI", "stepfun-ai", "baidu",
    "PaddlePaddle", "tencent", "Tencent-Hunyuan", "ByteDance", "ByteDance-Seed",
    "bytedance-research", "XiaomiMiMo", "inclusionAI", "meituan-longcat", "rednote-hilab",
    "Kwai-Klear", "Kwaipilot", "internlm", "OpenGVLab", "baichuan-inc", "01-ai", "openbmb",
    "Skywork", "BAAI", "Alibaba-NLP",
    # Korea, India
    "LGAI-EXAONE", "upstage", "naver-hyperclovax", "kakaocorp", "sarvamai",
    # image, video, audio
    "black-forest-labs", "stabilityai", "Lightricks", "Wan-AI", "HiDream-ai", "fishaudio",
    "ResembleAI", "kyutai", "canopylabs", "sesame", "nari-labs", "bosonai",
]

# GitHub repositories whose new pull requests are checked for model names.
# Inference engines and SDKs often add support days before a launch.
GITHUB_PR_REPOS = [
    # inference engines and model libraries (support lands before launch)
    "huggingface/transformers", "huggingface/diffusers", "vllm-project/vllm",
    "ggml-org/llama.cpp", "sgl-project/sglang", "ollama/ollama", "ml-explore/mlx-lm",
    "NVIDIA/TensorRT-LLM", "InternLM/lmdeploy", "comfyanonymous/ComfyUI",
    # model catalogues and gateways
    "sst/models.dev", "BerriAI/litellm", "vercel/ai",
    # official SDKs and CLIs
    "openai/codex", "openai/openai-python", "openai/openai-node",
    "openai/openai-agents-python", "anthropics/anthropic-sdk-python",
    "anthropics/anthropic-sdk-typescript", "anthropics/claude-agent-sdk-python",
    "google-gemini/gemini-cli", "googleapis/python-genai", "googleapis/js-genai",
    "xai-org/xai-sdk-python", "QwenLM/qwen-code", "MoonshotAI/kimi-cli",
    # coding agents that add new models quickly
    "sst/opencode", "cline/cline", "Kilo-Org/kilocode", "RooCodeInc/Roo-Code",
    "continuedev/continue", "charmbracelet/crush",
]

# Files that hold an official list of model IDs. New IDs in them are reported.
# (repo, branch, path)
SDK_FILES = [
    ("openai/openai-python", "main", "src/openai/types/shared/chat_model.py"),
    ("openai/openai-python", "main", "src/openai/types/shared/responses_model.py"),
    ("openai/openai-node", "master", "src/resources/shared.ts"),
    ("anthropics/anthropic-sdk-python", "main", "src/anthropic/types/model_param.py"),
    ("anthropics/anthropic-sdk-typescript", "main", "src/resources/messages/messages.ts"),
    ("google-gemini/gemini-cli", "main", "packages/core/src/config/models.ts"),
]

# npm packages: each new version is downloaded and scanned for model IDs.
# Claude Code's own release bucket (the native installer downloads from here). A new
# build is uploaded here, "staged", hours before the same version reaches npm, so
# npm_packages also checks this for versions newer than the one on npm.
STAGED_BUILDS = {
    "@anthropic-ai/claude-code":
        "https://storage.googleapis.com/claude-code-dist-86c565f3-f756-42ad-8dfa-d59b1c096819"
        "/claude-code-releases",
}

NPM_PACKAGES = [
    # official CLIs and SDKs
    "@anthropic-ai/claude-code", "@google/gemini-cli", "@openai/codex",
    "@anthropic-ai/sdk", "openai", "@google/genai", "@qwen-code/qwen-code",
    "@mistralai/mistralai", "groq-sdk", "@github/copilot",
    # Vercel AI SDK providers: each lists the model IDs of one provider
    "@ai-sdk/openai", "@ai-sdk/anthropic", "@ai-sdk/google", "@ai-sdk/google-vertex",
    "@ai-sdk/xai", "@ai-sdk/mistral", "@ai-sdk/deepseek", "@ai-sdk/moonshotai",
    "@ai-sdk/alibaba", "@ai-sdk/amazon-bedrock", "@ai-sdk/togetherai", "@ai-sdk/fireworks",
    "@ai-sdk/groq", "@ai-sdk/cerebras", "@ai-sdk/deepinfra", "@ai-sdk/perplexity",
    "@ai-sdk/gateway",
    # coding agents
    "opencode-ai", "@kilocode/cli", "cline",
]

# Words (regular expressions) that make a pull-request title worth reporting.
MODEL_WORDS = [
    "gpt", "codex", "sora", "claude", "opus", "sonnet", "haiku", "fable", "mythos",
    "gemini", "gemma", "veo", "imagen", "nano.banana", "grok", r"llama[ -]?\d", "muse",
    "qwen", "qwq", "deepseek", "glm", "kimi", "minimax", "hailuo", "mistral", "magistral",
    "devstral", "codestral", "pixtral", "ministral", "voxtral", "nemotron", r"phi-?\d",
    "granite", "olmo", "hunyuan", "ernie", "doubao", "seed-?oss", "seedance", "seedream",
    r"step-?\d", "mimo", "longcat", "lfm", "command-a", "aya", "jamba", "internlm",
    r"intern-?s\d", "internvl", "exaone", "hyperclova", "solar", "sarvam", "falcon",
    "minicpm", "baichuan", "kling", r"wan ?\d", "flux", "ling-", "ring-", "kat-",
    "reka", "sonar", "nova", "dots", "skywork", "apertus", "smollm", "cogito",
    "new model", "add model", "add support for",
]

# Model-ID families recognised inside code and packages.
MODEL_ID_FAMILIES = [
    "gpt", "o[1-9]", "codex", "sora", "chatgpt", "claude", "gemini", "gemma", "veo",
    "imagen", "grok", "llama", "muse", "qwen", "qwq", "deepseek", "glm", "kimi",
    "minimax", "hailuo", "mistral", "magistral", "devstral", "codestral", "pixtral",
    "ministral", "voxtral", "nemotron", "phi", "granite", "olmo", "hunyuan", "ernie",
    "doubao", "seedance", "seedream", "mimo", "longcat", "lfm", "jamba", "internlm",
    "internvl", "exaone", "hyperclova", "sarvam", "falcon", "minicpm", "baichuan",
    "kling", "flux", "sonar", "skywork", "apertus", "smollm", "cogito",
    "wan", "nova", "step", "ling", "aya", "command", "molmo", "lyria", "seed",
    "solar", "reka", "trinity", "kat",
]

# Telegram and Discord messages carry at most this many items each.
MAX_ITEMS_PER_MESSAGE = 12
# If one source suddenly reports more new items than this, the run treats it as
# a format change and re-baselines that source quietly instead of spamming.
FLOOD_LIMIT = 80

BRAND = "Tracker by Anika"

# Bump this whenever the lists or matching rules change in a way that makes old
# items look new. The next run then re-baselines everything without alerts.
RULES_VERSION = 3

# Public web pages scanned for model IDs: official model and pricing docs,
# Chinese platforms, gateways, leaderboards and download pages.
WEB_PAGES = [
    # official model lists, pricing and changelogs
    ("Gemini API docs", "https://ai.google.dev/gemini-api/docs/models"),
    ("Gemini API changelog", "https://ai.google.dev/gemini-api/docs/changelog"),
    ("Gemini API pricing", "https://ai.google.dev/gemini-api/docs/pricing"),
    ("Vertex AI docs", "https://cloud.google.com/vertex-ai/generative-ai/docs/models"),
    ("Vertex AI pricing", "https://cloud.google.com/vertex-ai/generative-ai/pricing"),
    ("Claude docs", "https://docs.claude.com/en/docs/about-claude/models/overview"),
    ("Claude pricing", "https://docs.claude.com/en/docs/about-claude/pricing"),
    ("OpenAI docs", "https://platform.openai.com/docs/models"),
    ("OpenAI pricing", "https://platform.openai.com/docs/pricing"),
    ("OpenAI changelog", "https://platform.openai.com/docs/changelog"),
    ("xAI docs", "https://docs.x.ai/docs/models"),
    ("Mistral docs", "https://docs.mistral.ai/getting-started/models/models_overview/"),
    ("DeepSeek docs", "https://api-docs.deepseek.com/quick_start/pricing"),
    ("Azure AI Foundry", "https://learn.microsoft.com/en-us/azure/ai-foundry/foundry-models/concepts/models-sold-directly-by-azure"),
    ("Groq docs", "https://console.groq.com/docs/models"),
    ("Cerebras docs", "https://inference-docs.cerebras.ai/models/overview"),
    ("Perplexity docs", "https://docs.perplexity.ai/getting-started/models"),
    # Chinese platforms
    ("Alibaba Model Studio", "https://help.aliyun.com/zh/model-studio/models"),
    ("Alibaba new models", "https://help.aliyun.com/zh/model-studio/newly-released-models"),
    ("Zhipu docs", "https://docs.bigmodel.cn/cn/guide/start/model-overview"),
    ("Moonshot pricing", "https://platform.moonshot.cn/docs/pricing/chat"),
    ("MiniMax docs", "https://platform.minimaxi.com/document/Models"),
    ("Baidu Qianfan", "https://cloud.baidu.com/doc/qianfan-docs/s/7m95lyy43"),
    ("SiliconFlow", "https://siliconflow.cn/models"),
    # model libraries and leaderboards
    ("Ollama library", "https://ollama.com/search?o=newest"),
    ("Artificial Analysis", "https://artificialanalysis.ai/leaderboards/models"),
    ("Design Arena", "https://www.designarena.ai/leaderboard"),
    ("Yupp leaderboard", "https://yupp.ai/leaderboard"),
    # download pages sometimes name models before launch
    ("Antigravity download page", "https://antigravity.google/download"),
]

# Public model catalogues (JSON). "curated" ones report every entry; the others
# also list community fine-tunes, so only known model families are reported.
CATALOGS = [
    ("LiteLLM price list", "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json", "litellm", True),
    ("Vercel AI Gateway", "https://ai-gateway.vercel.sh/v1/models", "openai", True),
    ("Hugging Face Inference Providers", "https://router.huggingface.co/v1/models", "openai", False),
    ("DeepInfra", "https://api.deepinfra.com/models/list", "deepinfra", False),
    ("Chutes", "https://llm.chutes.ai/v1/models", "openai", False),
    ("Novita", "https://api.novita.ai/v3/openai/models", "openai", False),
    ("NVIDIA NIM", "https://integrate.api.nvidia.com/v1/models", "openai", False),
    ("SambaNova", "https://api.sambanova.ai/v1/models", "openai", True),
    # Featherless dropped: it lists community fine-tunes from Hugging Face, not lab models
]

# VS Code extensions (Marketplace IDs). Each new version is downloaded and scanned.
VSCODE_EXTENSIONS = [
    "anthropic.claude-code", "openai.chatgpt", "GitHub.copilot-chat",
    "Google.geminicodeassist", "saoudrizwan.claude-dev", "kilocode.Kilo-Code",
    "Alibaba-Cloud.tongyi-lingma", "MarsCode.marscode-extension",
    "AmazonWebServices.amazon-q-vscode", "Tencent-Cloud.coding-copilot",
    "qwenlm.qwen-code-vscode-ide-companion",
]

# Desktop apps: each new version is downloaded and scanned (see sources/apps.py).
DESKTOP_APPS = ["cursor", "windsurf", "windsurf-next", "antigravity", "antigravity-ide", "antigravity-cli", "chatgpt-mac"]  # Kiro: no Linux build link yet

# Web apps whose browser code is scanned on every deploy: (label, page, follow
# chunk references inside the scripts one level deeper).
WEB_APPS = [
    # (label, page, follow chunk references, also report new interface text)
    ("ChatGPT", "https://chatgpt.com/", False, True),
    ("Gemini", "https://gemini.google.com/app", False, True),
    ("Google AI Studio", "https://aistudio.google.com/", False, True),
    ("Grok", "https://grok.com/", False, True),
    ("Microsoft Copilot", "https://copilot.microsoft.com/", False, True),
    ("Z.ai GLM", "https://chat.z.ai/", True, False),
    ("Kimi", "https://www.kimi.com/", True, False),
    ("MiniMax Agent", "https://agent.minimax.io/", False, False),
    ("Doubao", "https://www.doubao.com/chat/", False, False),
    ("Yuanbao Tencent", "https://yuanbao.tencent.com/", False, False),
]

# Official blogs, release notes and changelogs: (label, url, kind, link pattern).
NEWS = [
    ("OpenAI news", "https://openai.com/news/rss.xml", "feed", ""),
    ("ChatGPT release notes", "https://help.openai.com/en/articles/6825453-chatgpt-release-notes", "headings", ""),
    ("Anthropic news", "https://www.anthropic.com/news", "links", r"^/news/[\w-]+/?$"),
    ("Claude API release notes", "https://docs.claude.com/en/release-notes/overview", "headings", ""),
    ("Claude app release notes", "https://support.claude.com/en/articles/12138966-release-notes", "headings", ""),
    ("Google AI blog", "https://blog.google/technology/ai/rss/", "feed", ""),
    ("Google DeepMind blog", "https://deepmind.google/blog/rss.xml", "feed", ""),
    ("Google Developers blog", "https://developers.googleblog.com/feeds/posts/default", "feed", ""),
    ("xAI news", "https://x.ai/news", "links", r"^/news/[\w-]+/?$"),
    ("Mistral news", "https://mistral.ai/news", "links", r"^/news/[\w-]+/?$"),
    ("DeepSeek news", "https://api-docs.deepseek.com/", "links", r"/news/news\d+"),
    ("Qwen blog", "https://qwenlm.github.io/blog/index.xml", "feed", ""),
    ("MiniMax news", "https://www.minimax.io/news", "links", r"^/news/[\w-]+/?$"),
    ("ByteDance Seed blog", "https://seed.bytedance.com/en/blog", "links", r"/blog/[\w-]+"),
    ("Hugging Face blog", "https://huggingface.co/blog/feed.xml", "feed", ""),
    ("Claude Code releases", "https://github.com/anthropics/claude-code/releases.atom", "feed", ""),
    ("Codex releases", "https://github.com/openai/codex/releases.atom", "feed", ""),
    ("Gemini CLI releases", "https://github.com/google-gemini/gemini-cli/releases.atom", "feed", ""),
    ("Cursor changelog", "https://cursor.com/changelog", "links", r"^/changelog/[\w.-]+/?$"),
]


# Help centres: every article is re-read in turn (see sources/help_centers.py).
HELP_CENTERS = [
    {"label": "Claude help center", "org": "anthropic",
     "start": "https://support.claude.com/sitemap.xml",
     "articles": r"^https://support\.claude\.com/en/articles/\d"},
    {"label": "ChatGPT help center", "org": "openai",
     "start": "https://help.openai.com/en/",
     "articles": r"^https://help\.openai\.com/en/articles/\d",
     "lists": r"^https://help\.openai\.com/en/collections/\d",
     "delay": 1, "per_run": 25},  # robots.txt asks for one second between requests
    {"label": "Gemini help center", "org": "google",
     "start": "https://support.google.com/gemini/?hl=en",
     "articles": r"^https://support\.google\.com/gemini/answer/\d+$",
     "lists": r"^https://support\.google\.com/gemini/topic/\d+$", "query": "?hl=en"},
]
HELP_ARTICLES_PER_RUN = 40  # per help centre; about an hour for a full round

# ---------- interviews: videos with AI leaders taking off on YouTube ----------
# (name on the card, word that gives the company, pattern in the title)
INTERVIEW_PEOPLE = [
    ("Sam Altman", "openai", r"\baltman\b|\bopenai(?:'s)? ceo\b"),
    ("Greg Brockman", "openai", r"\bbrockman\b"),
    ("Dario Amodei", "anthropic", r"\bdario\b|(?<!daniela )\bamodei\b|\banthropic(?:'s)? ceo\b"),
    ("Jensen Huang", "nvidia", r"\bjensen\b|\bnvidia(?:'s)? ceo\b"),
    ("Elon Musk", "xai", r"\belon\b|\bmusk\b"),
    ("Mark Zuckerberg", "facebook", r"\bzuckerberg\b|\bzuck\b|\bmeta(?:'s)? ceo\b"),
    ("Demis Hassabis", "google", r"\bhassabis\b|\bdemis\b|\bdeepmind(?:'s)? ceo\b"),
    ("Sundar Pichai", "google", r"\bpichai\b|\bsundar\b|\bgoogle(?:'s)? ceo\b"),
    ("Satya Nadella", "microsoft", r"\bnadella\b|\bsatya\b|\bmicrosoft(?:'s)? ceo\b"),
    ("Mustafa Suleyman", "microsoft", r"\bsuleyman\b"),
    ("Ilya Sutskever", "sutskever", r"\bsutskever\b|\bilya\b"),
    ("Andrej Karpathy", "karpathy", r"\bkarpathy\b"),
    ("David Sacks", "sacks", r"\bdavid\s+sacks\b|\bai (?:czar|tsar) sacks\b"),
    ("Clément Delangue", "huggingface", r"\bdelangue\b|\bhugging face(?:'s)? (?:co-founder (?:and |& ))?ceo\b"),
    ("Mira Murati", "thinkingmachines", r"\bmurati\b"),
    ("Daniela Amodei", "anthropic", r"\bdaniela amodei\b"),
    ("Yann LeCun", "lecun", r"\blecun\b"),
    ("Geoffrey Hinton", "hinton", r"\bgeoff(?:rey)? hinton\b"),
    ("Yoshua Bengio", "bengio", r"\byoshua bengio\b"),
    ("Fei-Fei Li", "worldlabs", r"\bfei[- ]?fei li\b|李飞飞"),
    ("Andrew Ng", "deeplearning", r"\bandrew ng\b|吴恩达"),
    ("Noam Shazeer", "google", r"\bshazeer\b"),
    ("Jeff Dean", "google", r"\bjeff(?:rey)? dean\b"),
    ("François Chollet", "chollet", r"\bchollet\b"),
    ("Arthur Mensch", "mistral", r"\barthur mensch\b|\bmistral(?: ai)?(?:'s)? ceo\b"),
    ("Aravind Srinivas", "perplexity", r"\baravind srinivas\b|\bperplexity(?:'s)? ceo\b"),
    ("Alexandr Wang", "wang", r"\balexandr wang\b"),
    ("Liang Wenfeng", "deepseek", r"\b(?:liang wenfeng|wenfeng liang)\b|梁文锋"),
    ("Lisa Su", "amd", r"\blisa su\b|\bamd(?:'s)? ceo\b"),
    ("Aidan Gomez", "cohere", r"\baidan gomez\b|\bcohere(?:'s)? ceo\b"),
]
INTERVIEW_MIN_VIEWS = 10000
INTERVIEW_WINDOW_DAYS = 5  # [published, published + 120 hours), shared with the desktop clipper

# A separate, link-only alert for old interviews. Never lower the new-video bar.
REVIVAL_MIN_GAIN = 10_000
REVIVAL_COOLDOWN_DAYS = 7
# Optional public originals that have already fallen out of the latest 15 uploads.
# A phrase is only a search hint, not proof that a re-upload is the same video.
INTERVIEW_ARCHIVE = {
    "rXox_xc-ddM": {
        "channel": "All-In Podcast", "published": "2026-07-25",
        "title": "David Sacks: Anthropic Wants to Kill Open Source AI in America",
        "phrase": "put a dagger through the heart of the entire American open source ecosystem",
    },
}

# Whole shows: every new episode counts, whoever is on it and from the first view.
# (name, YouTube playlist, word that gives the company, who speaks)
INTERVIEW_SHOWS = [
    ("Release Notes", "PLOU2XLYxmsIIJoHc47Lg92gfgzZPyfW7Y", "google", "the guests from Google"),
]
INTERVIEW_CHANNELS = [
    ("60 Minutes", "UCsN32BtMd0IoByjJRNF12cw"),
    ("CBS Mornings", "UC-SJ6nODDmufqBzPBwCvYvQ"),
    ("a16z", "UC9cn0TuPq4dnbTY-CBsm8XA"),
    ("Lex Fridman", "UCSHZKyawb77ixDdsGog4iWA"),
    ("Dwarkesh Patel", "UCXl4i9dYBrFOabk0xGmbkRA"),
    ("Cleo Abram", "UC415bOPUcGSamy543abLmRA"),
    ("Fortune", "UCP2gdh7HfjgCoi8lO50dA5w"),
    ("CNBC", "UCvJJ_dzjViJCoLf5uKUTwoA"),
    ("CNBC Television", "UCrp_UI8XtuYfpiqluWLD7Lw"),
    ("Y Combinator", "UCcefcZRL2oaA_uBNeo5UOWg"),
    ("OpenAI", "UCXZCJLdBC09xxGZ6gcdrc6A"),
    ("Anthropic", "UCrDwWp7EBBv4NwvScIpBDOA"),
    ("The Diary Of A CEO", "UCGq-a57w-aPwyi3pW7XLiHw"),
    ("Theo Von", "UC5AQEUAwCh1sGDvkQtkDWUQ"),
    ("All-In Podcast", "UCESLZhusAkFfsNsApnjF_Cg"),
    ("Big Technology", "UCaKiCexVhZ459j9sZ2e7XdQ"),
    ("TED", "UCAuUUnT6oDeKwE6v1NGQxug"),
    ("Axios", "UCfU4-ArXuSX0tpyApyklMAg"),
    ("WSJ", "UCK7tptUDHh-RYDsdxO1-5QQ"),
    ("Stripe", "UCM1guA1E-RHLO2OyfQPOkEQ"),
    ("Hard Fork", "UCZcR2SVWaGWNlMqPxvQS3vw"),
    ("No Priors", "UCSI7h9hydQ40K5MJHnCrQvw"),
    ("Lenny's Podcast", "UC6t1O76G0jYXOAoYCm153dA"),
    ("Bloomberg Television", "UCIALMKvObZNtJ6AmdCLP7Lg"),
    ("Bloomberg Originals", "UCUMZ7gohGI9HcU9VNsr2FJQ"),
    ("Bloomberg Podcasts", "UChF5O40UBqAc82I7-i5ig6A"),
    ("Google DeepMind", "UCP7jMXSY2xbc3KCAE0MHQ-A"),
    ("Sequoia Capital", "UCWrF0oN6unbXrWsTN7RctTw"),
    ("20VC", "UCf0PBRjhf0rF8fWBIxTuoWA"),
    ("Acquired", "UCyFqFYfTW2VoIQKylJ04Rtw"),
    ("Joe Rogan", "UCzQUP1qoWDoEbmsQxvdjxgQ"),
    ("Nikhil Kamath", "UCnC8SAZzQiBGYVSKZ_S3y4Q"),
    ("The Verge", "UCddiUEpeqJcYeBxX1IVBKvQ"),
    ("Peter Diamandis", "UCvxm0qTrGN_1LMYgUaftWyQ"),
    ("TBPN", "UC-DRzaGnL_vtBUpCFH5M0tg"),
    ("Norges Bank", "UCRhQsN8AVIfZuBNeRV1A37w"),
    ("World Economic Forum", "UCw-kH-Od73XDAt7qtH9uBYA"),
    ("Latent Space", "UCxBcwypKK-W3GHd_RZ9FZrQ"),
    ("The Economist", "UC0p5jTq6Xx_DosDFxVXnWaQ"),
    ("Machine Learning Street Talk", "UCMLtBahI5DMrt0NPvDSoIRQ"),
    ("Unsupervised Learning", "UCnCikd0s4i9KoDtaHPlK-JA"),
    ("Bg2 Pod", "UC-yRDvpR99LUc5l7i7jLzew"),
    ("NVIDIA", "UCHuiy8bXnmK5nisYHUd1J5g"),
    ("Microsoft", "UCFtEEv80fQVKkD4h1PF-Xqw"),
    ("WIRED", "UCftwRNsjfRo08xYE31tkiyw"),
    ("The New York Times", "UCqnbDFdCpuN8CMEg0VuEBqA"),
    ("Andrew Huberman", "UC2D2CMWXMOVWx7giW1n3LIg"),
    ("Tucker Carlson", "UCGttrUON87gWfU6dMWm1fcA"),
]

# ---------- live stream clips about AI (Twitch) ----------
CLIP_MIN_VIEWS = 300        # when the clip's title names AI
CLIP_POPULAR_VIEWS = 2000   # when only other clips of the same stream do
CLIP_MAX_AGE_DAYS = 2
CLIP_CHANNELS = [
    "xqc", "zackrawrr", "asmongold", "lirik", "stableronaldo", "extraemily", "hasanabi", "kaicenat",
    "theprimeagen", "tsoding", "theo", "piratesoftware", "quin69", "dougdoug", "jynxzi", "caseoh_",
    "jasontheween", "sodapoppin", "moonmoon", "atrioc", "ludwig", "northernlion", "forsen", "nl_kripp",
    "emiru", "plaqueboymax", "summit1g", "shroud", "tarik", "hutchmf", "pokimane", "jerma985",
    "loltyler1", "ishowspeed", "willneff", "cinna", "cohhcarnage", "timthetatman",
]
