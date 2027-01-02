# model-tracker

自动监控各家大模型的新名字、新版本，发现新东西就推送到 Telegram（也支持 Discord），附一张可以直接发推的卡片图。

## 现在在盯什么

不需要 key 的：

| 来源 | 盯什么 | 文件 |
|---|---|---|
| LMArena | 竞技场里所有模型，包括匿名代号（boss-bandit、inkling 这类）。每个新检查点都推，带公司和检查点创建时间 | `tracker/sources/arena.py` |
| OpenRouter | 新上架的模型，带价格和上下文长度；匿名测试模型（stealth / cloaked）单独标出 | `tracker/sources/openrouter.py` |
| models.dev | 开源的全网模型目录，覆盖几十家平台（含 Groq、Together、Fireworks、DeepInfra 等小众平台），任何一家第一次列出某个模型就推 | `tracker/sources/modelsdev.py` |
| Hugging Face | 70 多个官方账号的新仓库：美国、欧洲、中国、韩国、印度的大小模型公司，加上图像、视频、语音模型公司 | `tracker/sources/huggingface.py` |
| GitHub PR | 30 多个仓库：transformers、vLLM、llama.cpp、SGLang、MLX、ComfyUI 等推理框架，models.dev、LiteLLM，各家官方 SDK 和 CLI，Cline、Kilo、Roo、OpenCode 等编程工具。只推标题里“新增/支持某模型”的 PR | `tracker/sources/github_prs.py` |
| models.dev 同步名单 | 同步机器人的 PR 正文里列的 Skipped remote IDs：厂商接口已经返回、但还没有公开资料的模型 ID（如 `gemini-4-cobalt-m-eap`） | `tracker/sources/sync_notes.py` |
| SDK 源码 | OpenAI、Anthropic、Google 官方 SDK 里的模型名列表 | `tracker/sources/sdk_files.py` |
| npm | 30 个安装包：Claude Code、Codex、Gemini CLI、Qwen Code、GitHub Copilot CLI、OpenCode、Kilo、Cline，以及 Vercel AI SDK 里各家平台的包。每出新版就下载下来扫一遍模型名 | `tracker/sources/npm_packages.py` |
| 网页 | 29 个公开页面：OpenAI、Claude、Gemini、Vertex、xAI、Mistral、DeepSeek、Azure、Groq、Cerebras、Perplexity 的模型和价格文档，阿里百炼、智谱、Kimi、MiniMax、百度千帆、硅基流动，Ollama 模型库，Artificial Analysis、Design Arena、Yupp 排行榜，Antigravity 下载页。页面上第一次出现某个模型名就推 | `tracker/sources/web_pages.py` |
| 模型目录 | LiteLLM 价格表、Vercel AI Gateway、Hugging Face 推理平台、DeepInfra、Chutes、Novita、NVIDIA NIM、SambaNova、Featherless 的公开模型列表 | `tracker/sources/catalogs.py` |
| 客户端和插件 | Cursor、Windsurf、Antigravity（桌面版、IDE、命令行版 agy）、Kiro、ChatGPT Mac 版，以及 Claude Code、Codex、Copilot、Gemini Code Assist、Cline、Kilo、通义灵码、MarsCode、Amazon Q、腾讯云 CodeBuddy、Qwen Code 的 VS Code 插件。每出新版就下载下来扫一遍模型名 | `tracker/sources/apps.py` |
| 网页版前端代码 | ChatGPT、Gemini、AI Studio、Grok、Copilot、智谱 Z.ai、Kimi、MiniMax、豆包、元宝的网页代码。每次上线新版本，只下载新文件，找新出现的模型名和新的英文界面文字（新功能还没打开前，按钮和提示文字往往已经在代码里了） | `tracker/sources/web_apps.py` |
| 官方博客和更新日志 | OpenAI、ChatGPT 更新日志、Anthropic、Claude 更新日志、Google AI、DeepMind、Google 开发者博客、xAI、Mistral、DeepSeek、Qwen、MiniMax、字节 Seed、Hugging Face，Claude Code、Codex、Gemini CLI 的版本发布，Cursor 更新日志 | `tracker/sources/news.py` |
| 帮助中心文章 | Claude、ChatGPT、Gemini 帮助中心的每一篇英文文章，轮流重读（Claude、Gemini 约一小时一轮，ChatGPT 约两小时），新文章和新增的句子都推 | `tracker/sources/help_centers.py` |

需要你自己的 key 的（填了哪家查哪家，没填自动跳过）：

| 来源 | 要填的 Secret 名字 | 文件 |
|---|---|---|
| Google Cloud 计费价格目录（Gemini API 和 Vertex AI 的价格条目，新模型常常先出现在这里） | `GOOGLE_CLOUD_API_KEY` | `tracker/sources/gcp_billing.py` |
| 各家 API 的模型列表 | `OPENAI_API_KEY` `ANTHROPIC_API_KEY` `GEMINI_API_KEY` `XAI_API_KEY` `MISTRAL_API_KEY` `DEEPSEEK_API_KEY` `MOONSHOT_API_KEY` `ZHIPU_API_KEY` `DASHSCOPE_API_KEY` `GROQ_API_KEY` `TOGETHER_API_KEY` `FIREWORKS_API_KEY` `CEREBRAS_API_KEY` | `tracker/sources/apis.py` |

SpaceXSI 的接口地址如果不是 `https://api.x.ai/v1/models`，在 Settings → Secrets and variables → Actions → **Variables** 里加一个 `XAI_MODELS_URL` 填正确地址。

要加或减监控对象，改 `tracker/config.py` 里的列表就行。

## 怎么运行

- GitHub Actions 每 5 分钟自动跑一次（GitHub 允许的最快频率，高峰期可能晚几分钟），配置在 `.github/workflows/tracker.yml`。
- **第一次运行只记录现有的东西当基准，不推送。** 之后只推送新出现的。
- 已经看到过的东西记在 GitHub Actions 的**私有缓存**里，不在仓库文件里。仓库公开也看不到你的发现。缓存万一丢了，下一次运行会重新记基准，不会刷屏。
- 同一个模型名在好几个 SDK、安装包和平台里出现，只推第一次看到的那次。
- 以后往名单里加新账号、新仓库、新安装包，第一次只记基准，不会把旧东西当新消息推。
- 某个来源突然冒出 80 条以上新东西（一般是对方改了格式），只发一条提醒，不刷屏。
- 某个来源连续失败 6 次，会推一条提醒。

## 接 Telegram（一次性设置）

1. Telegram 里找 **@BotFather**，发 `/newbot`，起名字，拿到 **Bot Token**。
2. 给你的新机器人随便发一句话。然后在浏览器打开
   `https://api.telegram.org/bot<你的Token>/getUpdates`，找到 `"chat":{"id": 数字` 里的数字，这就是 **Chat ID**。
   （想推到频道：把机器人加进频道设为管理员，在频道发一句话，再打开上面的链接，频道的 id 是 `-100` 开头的数字。）
3. 打开本仓库 **Settings → Secrets and variables → Actions → New repository secret**，添加两个：
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
4. 打开 **Actions → tracker → Run workflow**，mode 选 **test**，点运行。Telegram 收到一张测试卡片就说明通了。

### 发到群里

你本人（`TELEGRAM_CHAT_ID` 对应的账号）把机器人拉进群，最多几分钟后它会在群里打个招呼，之后新消息**私聊和群里都发**。私聊永远都会收到，跟有没有接群无关。

- 没认出来：在群里输入 `/`，点菜单里的 `/here`。不想发了：点 `/stop`，或把机器人移出群，就只发私聊。
- 只认你本人。别人把机器人拉进自己的群，什么也收不到。
- 群里全英文，只留 🔥 / 👀；私聊是中文（Gemini 翻译，模型名和代码名保留原样；翻译没成功就先发英文，不耽误）。来源故障、数量异常这类维护提醒仍发私聊。
- 发送失败会自动重试；卡片被拒就改发纯文字，不会丢。

想同时推 Discord：再加一个 `DISCORD_WEBHOOK_URL`。

**Token 和 Webhook 只存在 Secrets 里，不要发在任何聊天里，也不要写进代码。**

## 本地试跑

```bash
pip install -r requirements.txt
python -m tracker.run --dry        # 不推送，卡片存到 out/，不保存记录
python -m tracker.run --test --dry # 只生成一张测试卡片
```

## 速度和费用

每 5 分钟一次，私有仓库的免费额度（每月 2000 分钟）几天就用完。**把仓库设为公开**就不限分钟：Settings → General → 最下面 Danger Zone → Change visibility → Public。
公开后别人能看到代码和监控清单，看不到你的 Token、key 和发现记录。

## 发帖提醒

代码里出现名字不等于已经发布。发帖写 spotted in code、showed up in 这类说法。

## 改了规则以后

改了 `tracker/config.py` 里的名单或者匹配规则，记得把 `RULES_VERSION` 加 1。下一次运行会把所有来源静默重新存底，不会把旧东西当新的推送。

## 推送筛选

不是每个变化都推。规则在 `tracker/filters.py`：

- 只有**以前从没见过的模型**才推。同一个模型的日期版本、量化版本、推理档位（high、max）、preview 等变体，都算已经见过。
- LMArena 的匿名代号、OpenRouter 的隐身模型一律推。
- **开源权重单独推一次**：官方账号第一次放出某个模型的权重，就算这个模型已经在别处报过，也会再发一张 OPEN WEIGHTS 卡。仓库里真有权重文件才发，还没传完就下一轮再看。INT4、GGUF 这类压缩版和别家转载的不算。
- GitHub 改动只推“新增某个没见过的模型”，修 bug、调性能、加显卡支持的不推。
- 帮助中心：年龄验证、额度、套餐、数据共享这类规则常常只改帮助文章、不写进更新日志，所以单独盯。新文章推标题；老文章多了句子就推“Help article updated”，附上新增的前两句。只删字、改排版、“Updated 6 days ago”这种自己会变的字不推。刚加进来的帮助中心第一轮只记底，不推。
- 官方博客只推带新模型名或发布字眼（Introducing、launch、now available、preview 等）的文章；Claude Code、Codex、Gemini CLI 的版本更新只在提到新模型时推。
- 网页版新文字只推像新功能的：带产品名或功能名，或者带 new、beta、agent、mode 这类词的。

被筛掉的东西照样记录下来，运行日志里会显示 `skip:`。

## 应用新功能（像 Insider Insights 那样）

每个桌面应用和 VS Code 插件出新版本时，除了找新模型名，还会把代码里的设置项、组件名、开关名
和上一个版本对比，把新增的推送成一张卡片（带 `Version: 旧 → 新`）。第一次扫描某个应用只记录，不推送。

在仓库 Secrets 里加上 `GEMINI_API_KEY`（aistudio.google.com 免费申请）后，每条会由 Gemini
写成“功能名 + 原始 key + 一句说明”；没有这个 key 时，直接列出最有代表性的新字符串。
Gemini 忙或者免费额度用完时先存着，下一轮再问，不会丢。只推用户能看到、能用上的新功能，小设置和报错文字不推。

## 谷歌价格汇总

Google Cloud Billing 不再逐条推送价格条目，而是按模型汇总成一张卡：条目总数、Gemini API /
Vertex AI 各多少条，标准输入输出、缓存、Batch & Flex、Priority 每百万 token 价格。
已有模型的价格变了，会推一张 “Price change” 卡（旧价 → 新价）。

## 用型号名问官方接口（需要 key）

放了 `MOONSHOT_API_KEY` 后，每轮会拿几个“可能的下一个型号名”（kimi-k3.2-flash、kimi-k4 这类）
去问 Kimi 官方接口。不存在的名字和瞎编的名字回答一样；回答不一样（没权限、还没开放、或者直接能用）
就推送，通常说明模型正在准备上线。每轮最多问 8 个名字，问不存在的模型不花钱。

## 谷歌云额度清单

新模型常常先在谷歌云的额度清单里出现（每个模型的调用上限），然后才上价格表、才发布。机器人每轮用只读服务账号读 Vertex AI 和 Gemini API 两份清单，出现没见过的模型名就发卡，乱码名和测试条目会过滤掉。第一次运行只记下现有名字，不发卡。

需要 GitHub Secret `GCP_QUOTA_SA_JSON`：谷歌云服务账号的 JSON 钥匙，这个账号只给 `Cloud Quotas Viewer` 角色。

## AI 直播切片

每轮看 38 个 Twitch 主播（xQc、Asmongold、LIRIK、ThePrimeagen 等）最近两天被观众切出来的片段，挑讲 AI 的，视频直接发到电报：私聊配中文，群里配英文。

- 标题写了 AI、ChatGPT、Claude 这类词，满 300 播放就进候选。
- 最火的片段标题常常看不出内容（比如只写“BAND”），所以同一场直播里有人切过 AI 片段时，满 2000 播放的也进候选。
- 候选由 Gemini 看完视频再决定，不是真讲 AI 的、涉及政治或隐私的不发。同一个瞬间只发一次，每个主播 24 小时最多 3 条。

主播名单和门槛在 `tracker/config.py` 的 `CLIP_` 几项里。想看它这周会挑什么又不发出去：在 Actions 手动运行，mode 选 `clips`，看日志。

## 采访视频

盯 48 个 YouTube 频道、30 位人物（包括 David Sacks、Mira Murati、Fei-Fei Li、梁文锋等）。只匹配标题，播放满 1 万、发布未满 5 天才推新采访。谷歌 Release Notes 不限人名和播放量。名单、频道和门槛在 `tracker/config.py` 的 `INTERVIEW_` 几项里。
频道和长视频订阅独立读取。主订阅故障时检查上传列表并退避重试；订阅全部异常时，尝试从公开节目页核对最多两个匹配视频的发布日期和播放量。仅有长视频订阅时日志标为 `long only`，不代表短视频也覆盖到了。读取失败不会当成零播放量。
GitHub 发原片链接提示，不再另发未剪的原视频。电脑上的剪辑器每 10 分钟独立检查相同来源，使用同一个 `INTERVIEW_WINDOW_DAYS = 5`（从发布时间起 120 小时）。首次运行、新加人物和过去记作 baseline 的视频也按此窗口处理；已发送的不重发。每次成功立即记录，失败等 10、20、40 分钟，之后每小时重试，直到发送成功或视频过期。临时离开订阅列表的待剪视频也会重试。电脑须开机联网；本机检测范围可能与云端不同。

每条入选采访都会看，但只有过关的才发视频，**没过关也一定说明**，不会悄悄跳过：
- 先挑最多 5 个候选（30–75 秒，嘉宾在说、不是主持人提问），再逐个按剪出来的原话复审打分。要同时满足：8 分以上、嘉宾占七成以上、开头抓人、话说完、不停在没答的问题上。整条短视频和从短视频找回的原片也要过这一关。
- 内容好但剪坏的：按复审给的起止句重剪一次，再打一次分。
- 过关：发视频，私聊里附分数和其余候选的时间链接。群里只有标题、原话和链接。
- 没有一段过关：不发视频，只在私聊发一条文字，列出每个候选的分数、毛病和时间链接。
- Gemini 忙、没有字幕、YouTube 要登录等：不随便截一段，按下面的间隔重试，失败 3 次后私聊说明一次原因（“还没剪成，不是没有好内容”）。
- 觉得它看走眼了：双击 `clip-url.cmd`，粘贴 `链接 11:21-12:10`，就照这个时间剪，不再打分（起止会挪几秒，避免切断句子）。
- 门槛在 `tracker/clipper.py` 开头：`MIN_SCORE`、`MIN_GUEST`、`MIN_CLIP`、`MAX_CLIP`。
- 字幕只用原始语言：人工英文字幕优先，其次 YouTube 对原声的自动字幕（en-orig）。普通的自动 "en" 常是别的音轨机器翻译过来的（曾把 agent driven attack 译成 client-led attack），只有视频本身是英语、又没有原声轨时才用。
- 不停在没答的问题上：剪到主持人提问或插话就往后接，短的一问一答整轮保留，遇到长篇独白只收第一句，最长 2 分钟（75 秒再加 45 秒）。
- 竖版短视频（频道发的 Shorts）通常是长节目删减版，本身带字幕，还常停在提问处：先去同频道最近的长视频里找这段，找到就从原片剪，并接完回答；找不到就用原片（同样要过复审），不再叠第二层字幕。
- 字幕逐行排版：>> 处换人另起一行，去掉 uh、um 和 the the 这类结巴（pretty pretty 这种强调保留），每行不超过 42 个字符，不把 a、the、of 留在行尾，不留单个词一行。字幕接口故障时尝试本地转写。旧片回热不进入此队列。

首次安装用 `install-clipper.cmd`，更新用 `update-clipper.cmd`。可选的本地英文转写使用 `%LOCALAPPDATA%\AnikaInterviewClipper\speech-base-en-v1`（可通过 `CLIPPER_SPEECH_DIR` 指定）。在此目录的 `speech-lib` 安装 Python 3.12 的 `faster-whisper` 及其依赖，`base.en` 放置对应 CTranslate2 模型（含分词器）。模型只在本地加载，不在定时任务中下载。

### 旧视频重新走热（只发 Telegram 私聊链接）

- GitHub Actions 从匹配的采访中保留最近 100 条和 `INTERVIEW_ARCHIVE` 指定的原片。视频满 5 天后才记录回热基线；24 小时内新增至少 1 万播放且涨幅至少 20%，或直接增加 5 万，才提醒。脱离订阅列表的旧片轮询补查，每半小时最多 4 条。首次观测、数据过期或计数回落不触发。不是全站历史搜索。
- 提醒标出原日期和热度，同一来源同一视频成功推送后冷却 7 天。旧片不走新采访的下载、剪辑或群发流程。
- **可选的 X 提醒**由现有 Windows 剪辑器运行，默认关闭。若决定使用可能计费的 [X 官方近期搜索](https://docs.x.com/x-api/posts/search-recent-posts)，在本机 `clipper.env` 中同时配置 `X_BEARER_TOKEN` 和 `X_WATCH_ACCOUNTS`（逗号分隔的公开用户名，不含 @，建议少量）。不是 xAI 的 key。不要把密钥提交到仓库。移除任一项即停用。
- X 最多每小时取一页最近 24 小时的 25 条候选；AI 相关视频帖达到 5 万曝光或 1000 赞才提醒。引用旧视频帖、链接命中已知原片时给出日期；仅文案相似时标疑似，不能证实的标待核。不会把 X 发帖时间当作原片发布时间，也不自动发帖。

离线测试（不发送通知）：`python -m unittest discover -s tests`。
