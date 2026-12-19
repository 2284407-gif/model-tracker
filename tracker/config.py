"""What to watch. Edit these lists to add or remove targets."""

# Hugging Face organisations: every new public model repo is reported.
HF_ORGS = [
    "Qwen", "deepseek-ai", "zai-org", "moonshotai", "MiniMaxAI", "mistralai",
    "nvidia", "google", "meta-models", "meta-llama", "facebook", "microsoft", "openai", "xai-org",
    "ibm-granite", "allenai", "stepfun-ai", "baidu", "tencent", "ByteDance-Seed",
    "LiquidAI", "CohereLabs", "apple", "PrimeIntellect", "inclusionAI", "XiaomiMiMo",
    "black-forest-labs", "Lightricks", "HuggingFaceTB", "ai21labs", "internlm",
]

# GitHub repositories whose new pull requests are checked for model names.
# Inference engines and SDKs often add support days before a launch.
GITHUB_PR_REPOS = [
    "huggingface/transformers",
    "vllm-project/vllm",
    "ggml-org/llama.cpp",
    "sgl-project/sglang",
    "ollama/ollama",
    "openai/codex",
    "openai/openai-python",
    "openai/openai-node",
    "anthropics/anthropic-sdk-python",
    "anthropics/anthropic-sdk-typescript",
    "google-gemini/gemini-cli",
    "googleapis/python-genai",
    "googleapis/js-genai",
    "xai-org/xai-sdk-python",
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
    "@anthropic-ai/claude-code",
    "@google/gemini-cli",
    "@openai/codex",
    "@anthropic-ai/sdk",
    "openai",
    "@google/genai",
    "@qwen-code/qwen-code",
]

# Words (regular expressions) that make a pull-request title worth reporting.
MODEL_WORDS = [
    "gpt", "codex", "sora", "claude", "opus", "sonnet", "haiku", "fable", "mythos",
    "gemini", "gemma", "veo", "imagen", "grok", r"llama[ -]?\d", "muse", "qwen", "qwq",
    "deepseek", "glm", "kimi", "minimax", "mistral", "magistral", "devstral",
    "codestral", "nemotron", "phi-", "granite", "olmo", "hunyuan", "ernie", "seed-",
    "step-", "mimo", "lfm", "command-a", "jamba", "internlm", "intern-s",
    "new model", "add model", "add support for",
]

# Model-ID families recognised inside code and packages.
MODEL_ID_FAMILIES = [
    "gpt", "o[1-9]", "codex", "sora", "chatgpt", "claude", "gemini", "gemma", "veo",
    "imagen", "grok", "llama", "muse", "qwen", "qwq", "deepseek", "glm", "kimi",
    "minimax", "mistral", "magistral", "devstral", "codestral", "nemotron", "phi",
]

# Telegram and Discord messages carry at most this many items each.
MAX_ITEMS_PER_MESSAGE = 12
# If one source suddenly reports more new items than this, the run treats it as
# a format change and re-baselines that source quietly instead of spamming.
FLOOD_LIMIT = 80

BRAND = "Tracker by Anika"
