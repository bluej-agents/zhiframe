# 知象 · 本地体验版

知象是一款在自己电脑上运行的资料整理与内容创作工具。上传 PDF、Word（DOCX）、Markdown（MD）、TXT，或直接粘贴文本，即可提炼重点、逐条回到原文核对，再生成思维导图（支持导出 Markdown / Mermaid / SVG / PNG）、可编辑 PPT 与逐页 Word 口播稿（内置 4 套原创模板，支持导入自定义 `.pptx` 模板），以及讲解文案、网页提词器、无声字幕 MP4 或免费免 Key 的 AI 有声动画 MP4。

**第一次用，完成基础安装后，在首页点「体验完整示例」。** 你可以用预制内容练习核对原文、预览思维导图和下载文案。这个示例无需注册或配置 API Key。

由 bluej 制作，源码采用 MIT。第三方许可见 [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES)。

## 1. 在本机跑起来

1. 在 [GitHub 仓库](https://github.com/bluej-agents/zhiframe) 点 **Code → Download ZIP**（或使用 `git clone https://github.com/bluej-agents/zhiframe.git`），解压到自己可写的文件夹。解压后应能看到 `scripts`、`start-macos.command` 和 `start-windows.cmd`。需要固定版本时，从 [Releases](https://github.com/bluej-agents/zhiframe/releases) 下载对应的源码包。
2. 从 [Python 3.15.2 官方下载页](https://www.python.org/downloads/release/python-3152/) 的 **Files** 下载对应系统和处理器的安装包（也兼容 Python 3.11+）。
3. 按下面对应系统的步骤安装、启动，再在浏览器打开终端显示的地址，默认是 `http://127.0.0.1:8877/zhiframe/`。保持终端窗口打开，在首页点「体验完整示例」。

### Mac

选择 **macOS installer**（`.pkg`），按向导安装。然后打开「终端」，输入 `cd` 加一个空格，把解压后的知象文件夹拖进去，再按回车。依次运行以下命令，等基础安装完成再运行最后一行。

```sh
python3.15 --version
python3.15 scripts/install_local.py
sh start-macos.command
```

### Windows

选择 **Windows installer (64-bit)**（ARM 电脑选 ARM64），安装时勾选 **Add python.exe to PATH**。在解压后的知象文件夹空白处右键，选择「在终端中打开」。依次运行以下命令，等基础安装完成再运行最后一行。

```powershell
py -3.15 --version
py -3.15 scripts/install_local.py
.\start-windows.cmd
```

找不到 `py` 时，重新打开终端，运行 `python --version`。如果显示 `Python 3.11+`（建议 `Python 3.15.x`），可以用 `python scripts/install_local.py` 安装。安装完成后也可以双击 `start-windows.cmd` 启动。

基础安装会联网下载依赖，在知象文件夹内创建 `.venv` 和 `.env`。已有配置和资料会保留。提炼重点、导出思维导图和导出 PPT / Word 用基础安装即可；导出 MP4 视频才需要另装 Node 和 FFmpeg（见第 3 节）。

## 2. 用自己的资料

### 配置大模型（支持 8 种一键预设）

1. 在本机知象页面点击右上角 **“设置”**（或首页提示的 **“配置大模型”**）。
2. 在 **模型供应商** 下拉框中选择你使用的模型，切换后会自动填入推荐默认模型名和接口地址：
   - **DeepSeek**（默认，`deepseek-flash`）：[获取 API Key](https://platform.deepseek.com/api_keys)
   - **通义千问 (Qwen)**（`qwen-plus`，内置非流式兼容）：[阿里云百炼控制台](https://bailian.console.aliyun.com/)
   - **智谱 GLM**（`glm-4-flash`）：[智谱开放平台](https://open.bigmodel.cn/)
   - **Kimi（月之暗面）**（`kimi-k3`）：[Moonshot 开放平台](https://platform.moonshot.cn/)
   - **OpenAI (GPT)**（`gpt-4o-mini`）：[OpenAI Platform](https://platform.openai.com/api-keys)
   - **Google Gemini**（`gemini-2.5-flash`）：[Google AI Studio](https://aistudio.google.com/apikey)
   - **Ollama（本机模型）**（`http://127.0.0.1:11434/v1`，默认 `qwen2.5:7b`）：无需 API Key，数据仅在本机处理（需先在本机启动 Ollama 并拉取模型）
   - **自定义 OpenAI 兼容**：可填写任意兼容 OpenAI Chat Completions 的网关或模型接口（远程地址须使用 `https://`，本机回环地址允许 `http://`）
3. 粘贴对应的 **API Key**（本机 Ollama 可留空），按需调整模型名称，点击 **“保存本机设置”**。看到“已保存到本机”后，点击 **“返回资料”** 开始上传或粘贴内容。

**保存设置不会验证 Key、查询余额或产生费用。** 提炼、核对、整理分组和明确授权的 AI 辅助排版会请求你配置的模型接口，由你的 API 账户计费（本机 Ollama 除外）。聊天网页会员或积分不代表 API 有可用额度；模型输出仍需人工核对。

Key 只保存在这台电脑的 `.env`，保存后输入框会清空以避免回显，已有 Key 会保留；重启后不用重复填写。以后替换或清除已有 Key 时，再选择相应操作。配音设置默认折叠，可以先跳过。

不要把 Key 发到聊天、截图或 Git。不要上传无权处理的个人、客户或保密资料；使用云端模型时，请求会把所需文本发送给对应模型供应商。

如需手动配置，可编辑解压目录里的 `.env`。以下只是占位示例，不是可用 Key：

```dotenv
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=YOUR_DEEPSEEK_API_KEY
DEEPSEEK_MODEL=deepseek-flash
# 切换为 qwen / glm / kimi / openai / gemini / ollama / custom 时，可配置以下三项：
# LLM_API_KEY=YOUR_API_KEY
# LLM_MODEL=qwen-plus
# LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
ZHIFRAME_SPEECH_ENABLED=false
```

### 从上传到导出

1. **导入资料**：点「上传我的资料」选择 PDF、Word（`.docx`）、Markdown（`.md` / `.markdown`）或 TXT，或直接点首页 **「粘贴文本」** 粘贴纯文本 / Markdown（带 `#` 标题会自动保留章节定位）。单份文件不超过 8 MB，提取文字不超过 8 万字符；超长 PDF 超过单次 100 页上限时，可在弹窗中指定起止页码范围读取。扫描 PDF 需先转成可选中文字的文档。
2. **核对重点与模型核对**：点「提炼重点」后，从左侧目录逐条检查重点，点引用回到原文，改完点「保存修改」。缺依据的重点会显示「待核对」，可以从原文选段补上。补齐保存后，可点顶部 **「模型核对」** 对照原文复核；遇到漏项或无法定位的依据会标为「未能核对」，并保留其他有效结果，支持手动重试。
3. **思维导图与导出**：点「确认并查看成果」后，可在思维导图中按顺序或按主题分组交互展开查看，并直接导出 **Markdown 大纲（`.md`）**、**Mermaid（`.mmd`）**、**独立矢量 SVG** 与 **高清 PNG**。
4. **演示文稿（PPT + Word 口播稿）**：
   - 内置 **4 套完全独立版式架构的原创模板**：**彩带极简 · 商务演说**、**曜紫策略 · 商业提案**、**课堂手札 · 教育笔记**、**松间读本 · 东方读本**；
   - 支持 **导入自定义 `.pptx` 模板**（最高 32 MB，支持母版型企业模板、SlidesCarnival 模板及 Canva 导出的 `.pptx`，保留母版配色、背景与版式并在浏览器内高保真预览；导入的模板仅保存在本机）；
   - 支持本地免费「智能排版」「经典排版」和可选「AI 辅助」；点 **「预览并编辑」** 可逐页切换版式（图文插画 / 引用卡片 / 并列卡片 / 左右对比 / 流程步骤 / 循环闭环 / 宽版正文）、设置自定义页脚、修改逐页口播稿，再打包下载同版 **PPTX + Word 口播稿 ZIP**。在草稿阶段也可先点「预览 PPT 初稿」提前查看和下载（缺引用的页面会标为「待核对」）。
5. **讲解文案、提词器与动画**：在成果页「讲解动画与文案」中，可免费编辑并下载讲解文案 **TXT**、离线下载 **`.srt` 字幕**、开启内置 **网页提词器**（支持调速、调字号和镜像翻转）配合自行录屏，或直接导出无声 / AI 有声 MP4 动画（见第 3–4 节）。

重点条数由资料内容决定。长文返回超过 12 条时，工作区会保留全部通过校验的重点，PPT 按内容分页，动画画面放不下时自动翻页。

“我的资料”可以收起最近记录，或在确认后删除单份资料及全部资料。

附带虚构中文资料 `examples/stage-1/reading-corner.txt` 和有署名许可的英文整理资料 `examples/stage-1/snake-and-beats-en.txt`。中文、英文可用于提炼测试，但提炼质量由资料、账户模型与人工核对共同决定。

## 3. 可选的动画与免费语音导出

仅提炼、核对、导图导出、PPT / Word 导出、文案编辑、SRT 字幕与提词器不需要本节工具。导出 MP4 视频还需要 [Node.js 24 LTS](https://nodejs.org/en/download) 和 [FFmpeg / FFprobe](https://ffmpeg.org/download.html)（包含 `libx264`）。这些外部工具未随源码包捆绑。

Mac：安装 Node 的 macOS 安装包；如已使用 [Homebrew](https://brew.sh/)，可在终端运行 `brew install ffmpeg`。未安装 Homebrew 时先按其官方说明安装，或选择 FFmpeg 官方下载页列出的适合自己系统架构的构建。

Windows：安装 Node 的 Windows `.msi`；从 FFmpeg 官方下载页链接的 Windows 构建下载完整 ZIP、解压，把含 `ffmpeg.exe` 和 `ffprobe.exe` 的 `bin` 文件夹加到用户环境变量 `Path`（搜索“编辑账户的环境变量”→Path→编辑→新建）。重新打开终端。

在知象文件夹先检查：

```sh
node --version
npm --version
ffmpeg -version
ffprobe -version
```

然后运行一条安装命令即可同时配好无声动画与免费免 Key 有声动画：

- **Mac**：`python3.15 scripts/install_local.py --with-video`
- **Windows**：`py -3.15 scripts/install_local.py --with-video`

该命令会自动安装 Playwright、`edge-tts`（免费中文语音依赖）并检查编码器；后续如需单独补装 `edge-tts` 仍支持 `--with-voice`。

安装 `--with-video` 时，脚本会**优先自动检测并复用本机已安装的 Chrome 或 Edge**（写入 `.env` 的 `ZHIFRAME_CHROMIUM`），免去下载数百 MB 的 Playwright Chromium；未检测到本机浏览器（或显式传入 `--download-chromium`）时才会下载 Playwright Chromium。Linux 的浏览器系统库需自行按 Playwright 官方说明配置，本版未在 Linux 验收。

工具没有加入 Path 时，可在本机 `.env` 填写 `ZHIFRAME_NODE`、`ZHIFRAME_FFMPEG`、`ZHIFRAME_FFPROBE` 的完整路径；已有 Chrome / Edge 也可用 `ZHIFRAME_CHROMIUM` 指定其可执行文件。路径含空格时用双引号。不要直接改源码或分享这些本机路径。

- **无配音动画 MP4**：720p / 30fps，带字幕，按确认顺序展示全部重点，画面放不下时自动分页，最长支持 600 秒，全程本机离线合成。
- **免费免 Key 有声动画 MP4（Edge-TTS）**：安装 `--with-video` 后，在「制作动画 → AI 有声动画」中可直接选择 4 种免费中文音色（云希、晓晓、云健、晓伊）和语速（0.9x–1.2x），自动合成中文配音、语音同步 `.srt` 字幕与带声轨的 720p MP4（单次最多 12,000 字讲解内容，无需申请 API Key）。**隐私说明**：点击生成后，程序会将已确认的标题、概述与重点正文发送至微软 Edge 在线语音服务合成配音；如资料涉及保密或敏感信息，请改用「无配音动画」配合网页提词器自行口播（搭配本机 Ollama 可实现全流程数据不出本机）。

## 4. 可选的 MiniMax 配音设置

除了上述免费免 Key 的 Edge-TTS 有声动画与自行口播（文案 + SRT + 提词器），设置页折叠区域保留了 MiniMax 商用配音配置，可填自己的 MiniMax API Key、模型、音色与语速；只有启用并勾选费用确认后主动试听才请求语音服务，由你的 MiniMax API 账户计费。海螺网页积分与 API 额度不能当成同一余额。

当前 MiniMax 配置页支持保存与固定短句试听；已有完整配音演示需要独立导入的音轨，本源码包不包含这些音轨。真实 MiniMax 供应商配音的音质和账户可用性未在本次发布验收中测试。

## 5. 停止、排错与数据

关闭服务：回到终端按 Ctrl+C；下次用相同启动文件恢复。默认仅监听本机 `127.0.0.1`，不要改为公网或通过隧道分享，当前面向可信单用户本机使用。

- 页面打不开：确认终端没有退出，再打开上述完整地址。8877 端口被占用时，Mac 运行 `sh start-macos.command --port 8878`，Windows 运行 `.\start-windows.cmd --port 8878`，浏览器也改用 8878。
- 提炼失败：核对设置中的供应商、模型名、接口地址、Key、账户额度和网络；有 Key 不代表请求成功。失败时不会伪造结果。
- 找不到 `scripts/install_local.py`：当前终端不在解压后的知象文件夹；重新执行进入文件夹的步骤，不要只把 ZIP 改名。
- 基础安装失败：检查 `python3.15 --version`（Windows 为 `py -3.15 --version`）及网络，重试安装命令。下载超时、代理或证书错误请保留终端提示，勿关闭证书校验或使用不明镜像。
- Mac 官方 Python 安装器出现 `CERTIFICATE_VERIFY_FAILED`：打开“应用程序 → Python 3.15 → Install Certificates.command”，完成证书安装后重试；Homebrew 等其他来源按其安装说明处理。
- 已保存但 Key 输入框为空：这是防回显设计，看“已配置 · 未联网验证”状态即可；不要因为输入框为空反复申请新 Key。不要删除 `.env` 解决依赖问题。
- 动画失败：在 Mac 运行 `.venv/bin/python scripts/check_local.py --video`，Windows 运行 `.venv\Scripts\python.exe scripts\check_local.py --video`。缺工具时按「可选的动画与免费语音导出」一节配置。
- 有声动画提示缺少 `edge-tts`：重新运行带 `--with-video`（或 `--with-voice`）的安装脚本，或在虚拟环境执行 `.venv/bin/python -m pip install "edge-tts>=6.1"`；合成阶段需要可访问微软 Edge 语音服务的网络环境。
- PowerShell 提示禁止 npm.ps1：使用 `npm.cmd`，无需放宽系统脚本执行策略。

上传后的提取文字、草稿、确认、自定义 PPT 模板和产物保存在本机 `.zhiframe/`；原上传文档不另行长期保留。这个目录可能含敏感内容，不能因为叫“本地”就认为没有落盘。删除项目可删除对应资料；卸载前先停止服务，确认不再需要后删除整个解压文件夹（包括 `.env`、`.zhiframe` 和 `.venv`）。升级请解压到新目录，先备份旧目录中的本机资料和配置；不要用覆盖安装或复制旧数据库试探迁移。平台入口仅记录点击，不接收你本机的资料、任务成功数、用量或生成结果。

## 已实际验收的平台

公开主分支的基础安装、预制示例、多模型配置接口、PPT / Word / 思维导图导出和 MP4 渲染已在 macOS / Apple Silicon、Python 3.15.2 上验收。已有 Python 3.12 环境也完成了基础兼容检查。Windows 和 Linux 实机仍待验收。
