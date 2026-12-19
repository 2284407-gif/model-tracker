# model-tracker

自动监控各家大模型的新名字、新版本，发现新东西就推送到 Telegram（也支持 Discord），附一张可以直接发推的卡片图。

## 现在在盯什么（第一批，不需要任何 key）

| 来源 | 盯什么 | 文件 |
|---|---|---|
| OpenRouter | 新上架的模型，带价格和上下文长度 | `tracker/sources/openrouter.py` |
| Hugging Face | 30 个大厂官方账号的新模型仓库（Qwen、DeepSeek、GLM、Kimi、MiniMax、Mistral、NVIDIA、Google、Meta 等） | `tracker/sources/huggingface.py` |
| GitHub PR | transformers、vLLM、llama.cpp、SGLang、Ollama 和各家 SDK、CLI 的新 PR，标题里有模型名的才推 | `tracker/sources/github_prs.py` |
| SDK 源码 | OpenAI、Anthropic、Google 官方 SDK 里的模型名列表 | `tracker/sources/sdk_files.py` |
| npm | Claude Code、Codex、Gemini CLI、Qwen Code 和各家 SDK 每出新版，就下载下来扫一遍里面的模型名 | `tracker/sources/npm_packages.py` |

要加或减监控对象，改 `tracker/config.py` 里的列表就行。

## 怎么运行

- GitHub Actions 每 30 分钟自动跑一次（`.github/workflows/tracker.yml`）。
- **第一次运行只记录现有的东西当基准，不推送。** 之后只推送新出现的。
- 记录存在 `state/` 文件夹，机器人自己提交，不用管。
- 同一个模型名在好几个 SDK 和安装包里出现，只推一次。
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

想同时推 Discord：再加一个 `DISCORD_WEBHOOK_URL`。

**Token 和 Webhook 只存在 Secrets 里，不要发在任何聊天里，也不要写进代码。**

## 本地试跑

```bash
pip install -r requirements.txt
python -m tracker.run --dry        # 不推送，卡片存到 out/，不保存记录
python -m tracker.run --test --dry # 只生成一张测试卡片
```

## 速度和费用

私有仓库每月有 2000 分钟免费 Actions 额度。每 30 分钟一次大约用 1500 分钟，够用。
想更快（比如每 10 分钟），可以把仓库改成公开（公开仓库不限分钟，Token 仍然加密，但别人能看到你在盯什么），或者以后租一台小服务器。

## 发帖提醒

代码里出现名字不等于已经发布。发帖写 spotted in code、showed up in 这类说法。
