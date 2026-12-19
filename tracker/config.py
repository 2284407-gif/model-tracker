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
]

# Telegram and Discord messages carry at most this many items each.
MAX_ITEMS_PER_MESSAGE = 12
# If one source suddenly reports more new items than this, the run treats it as
# a format change and re-baselines that source quietly instead of spamming.
FLOOD_LIMIT = 80

BRAND = "Tracker by Anika"
