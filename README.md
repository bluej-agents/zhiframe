# 知象 · 本地体验版

知象是一款在自己电脑上运行的资料整理工具。上传 PDF、Word（DOCX）或 TXT，可以提炼重点、回到原文核对，再做成思维导图、讲解文案或可编辑的 PPT。

**第一次用，完成基础安装后，在首页点「体验完整示例」。** 你可以用预制内容练习核对原文、预览思维导图和下载文案。这个示例无需注册或配置 API Key。

由 bluej 制作，源码采用 MIT。第三方许可见 [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES)。

## 1. 在本机跑起来

1. 在 [GitHub 仓库](https://github.com/bluej-agents/zhiframe) 点 **Code → Download ZIP**，解压到自己可写的文件夹。解压后应能看到 `scripts`、`start-macos.command` 和 `start-windows.cmd`。需要固定版本时，从 [Releases](https://github.com/bluej-agents/zhiframe/releases) 下载对应的源码包。
2. 从 [Python 3.15.2 官方下载页](https://www.python.org/downloads/release/python-3152/) 的 **Files** 下载对应系统和处理器的安装包。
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

找不到 `py` 时，重新打开终端，运行 `python --version`。如果显示 `Python 3.15.x`，可以用 `python scripts/install_local.py` 安装。安装完成后也可以双击 `start-windows.cmd` 启动。

基础安装会联网下载依赖，在知象文件夹内创建 `.venv` 和 `.env`。已有配置和资料会保留。导出 PPT 用基础安装即可，导出 MP4 才需要另装 Node 和 FFmpeg。

## 2. 用自己的资料

### 配置 DeepSeek Key

1. 在本机知象页面点击 **“去配置 DeepSeek Key”** 或右上角 **“设置”**。
2. 打开 [DeepSeek 开放平台的 API Keys 页面](https://platform.deepseek.com/api_keys)，登录你的账户，在 API Keys 中创建并复制自己的 Key。API 账户需要有可用额度；聊天会员或网页登录成功不代表 API 有额度。
3. 回到知象，直接把 Key 粘贴到 **DeepSeek API Key** 输入框，模型名称先保留默认 `deepseek-flash`。
4. 点击 **“保存本机设置”**。看到“已保存到本机”后，点击 **“返回资料”**，再点“上传我的资料”。

**保存设置不会验证 Key、查询余额或产生费用。** 提炼、核对、整理分组和明确授权的 AI 辅助排版会请求 DeepSeek，由你的 API 账户计费。模型输出仍需人工核对。

Key 只保存在这台电脑的 `.env`，保存后输入框会清空以避免回显，已有 Key 会保留；重启后不用重复填写。以后替换或清除已有 Key 时，再选择相应操作。配音设置默认折叠，可以先跳过。

不要把 Key 发到聊天、截图或 Git。不要上传无权处理的个人、客户或保密资料；模型请求会把所需文本发给 DeepSeek。

如需手动配置，可编辑解压目录里的 `.env`。以下只是占位示例，不是可用 Key：

```dotenv
DEEPSEEK_API_KEY=YOUR_DEEPSEEK_API_KEY
DEEPSEEK_MODEL=deepseek-flash
ZHIFRAME_SPEECH_ENABLED=false
```

### 从上传到导出

1. 点「上传我的资料」选一份 PDF、DOCX 或 TXT，再点「提炼重点」。文件不超过 8 MB，PDF 不超过 100 页，提取文字不超过 8 万字符。扫描 PDF 需先转成可选中文字的文档。
2. 从左侧目录逐条检查重点，点引用回到原文。改完点「保存修改」。缺依据的重点会显示「待核对」，可以从原文选段补上。
3. 想先看讲稿和幻灯片，选一个模板，点「预览 PPT 初稿」。可以翻页看版式、修改口播，再下载包含 PPTX 和 Word 的 ZIP。缺引用的页面会标为「待核对」。
4. 补齐依据后，点「确认并查看成果」，进入知识摘要、思维导图、讲解文案和讲解动画。修改正文后需要重新确认。

补齐依据并保存后，点草稿页顶部的「模型核对」，再点「核对内容」。也可以从内容目录进入「内容核对」。模型会对照上传原文检查标题、概述和各条重点。遇到漏项或无法定位的依据，页面会标为「未能核对」，并保留其他通过校验的结果。点「重试核对」会再次调用模型。

重点条数由资料内容决定。长文返回超过 12 条时，工作区会保留全部通过校验的重点，PPT 继续按内容分页。

“我的资料”可以收起最近记录，或在确认后删除单份资料及全部资料。

附带虚构中文资料 `examples/stage-1/reading-corner.txt` 和有署名许可的英文整理资料 `examples/stage-1/snake-and-beats-en.txt`。中文、英文可用于提炼测试，但提炼质量由资料、账户模型与人工核对共同决定。

## 3. 可选的动画导出

仅提炼、核对、预览和下载 TXT 不需要本节工具。导出 MP4 还需要 [Node.js 24 LTS](https://nodejs.org/en/download) 和 [FFmpeg / FFprobe](https://ffmpeg.org/download.html)（包含 `libx264`）。这些外部工具未随源码包捆绑。

Mac：安装 Node 的 macOS 安装包；如已使用 [Homebrew](https://brew.sh/)，可在终端运行 `brew install ffmpeg`。未安装 Homebrew 时先按其官方说明安装，或选择 FFmpeg 官方下载页列出的适合自己系统架构的构建。

Windows：安装 Node 的 Windows `.msi`；从 FFmpeg 官方下载页链接的 Windows 构建下载完整 ZIP、解压，把含 `ffmpeg.exe` 和 `ffprobe.exe` 的 `bin` 文件夹加到用户环境变量 `Path`（搜索“编辑账户的环境变量”→Path→编辑→新建）。重新打开终端。

在知象文件夹先检查：

```sh
node --version
npm --version
ffmpeg -version
ffprobe -version
```

然后 Mac 运行 `python3.15 scripts/install_local.py --with-video`，Windows 运行 `py -3.15 scripts/install_local.py --with-video`。脚本安装 Playwright 和 Chromium，并检查浏览器、编码器；浏览器下载可能较大，需要网络和磁盘空间。Linux 的浏览器系统库需自行按 Playwright 官方说明配置，本版未在 Linux 验收。

工具没有加入 Path 时，可在本机 `.env` 填写 `ZHIFRAME_NODE`、`ZHIFRAME_FFMPEG`、`ZHIFRAME_FFPROBE` 的完整路径；已有 Chrome 也可用 `ZHIFRAME_CHROMIUM` 指定其可执行文件。路径含空格时用双引号。不要直接改源码或分享这些本机路径。

无声动画为 720p / 30fps，按确认顺序展示全部重点。画面放不下时自动分页。最长支持 600 秒，制作进度来自本机任务，速度取决于电脑性能。

## 4. 配音设置

你可以不配音，也可以导出文案和无声视频后自行录音、剪辑。设置页可填自己的 MiniMax API Key、模型、音色与语速；只有启用并勾选费用确认后主动试听才请求语音服务，由你的 MiniMax API 账户计费。海螺网页积分与 API 额度不能当成同一余额。

**此版尚未接通任意资料的完整在线配音生成。** 设置和短句试听可用不代表已能为整份资料自动配音；已有完整配音演示需要独立导入的音轨，本下载包不包含这些音轨。主流程请使用“讲解文案与无配音导出”。真实供应商配音的音质和账户可用性未在本次发布验收中测试。

## 5. 停止、排错与数据

关闭服务：回到终端按 Ctrl+C；下次用相同启动文件恢复。默认仅监听本机 `127.0.0.1`，不要改为公网或通过隧道分享，当前面向可信单用户本机使用。

- 页面打不开：确认终端没有退出，再打开上述完整地址。8877 端口被占用时，Mac 运行 `sh start-macos.command --port 8878`，Windows 运行 `.\start-windows.cmd --port 8878`，浏览器也改用 8878。
- 提炼失败：核对设置中的模型名、Key、账户额度和网络；有 Key 不代表请求成功。失败时不会伪造结果。
- 找不到 `scripts/install_local.py`：当前终端不在解压后的知象文件夹；重新执行进入文件夹的步骤，不要只把 ZIP 改名。
- 基础安装失败：检查 `python3.15 --version`（Windows 为 `py -3.15 --version`）及网络，重试安装命令。下载超时、代理或证书错误请保留终端提示，勿关闭证书校验或使用不明镜像。
- Mac 官方 Python 安装器出现 `CERTIFICATE_VERIFY_FAILED`：打开“应用程序 → Python 3.15 → Install Certificates.command”，完成证书安装后重试；Homebrew 等其他来源按其安装说明处理。
- 已保存但 Key 输入框为空：这是防回显设计，看“已配置 · 尚未联网验证”状态即可；不要因为输入框为空反复申请新 Key。不要删除 `.env` 解决依赖问题。
- 动画失败：在 Mac 运行 `.venv/bin/python scripts/check_local.py --video`，Windows 运行 `.venv\Scripts\python.exe scripts\check_local.py --video`。缺工具时按「可选的动画导出」一节配置。
- PowerShell 提示禁止 npm.ps1：使用 `npm.cmd`，无需放宽系统脚本执行策略。

上传后的提取文字、草稿、确认和产物在本机 `.zhiframe/`；原上传文件不另行长期保留。这个目录可能含敏感内容，不能因为叫“本地”就认为没有落盘。删除项目可删除对应资料；卸载前先停止服务，确认不再需要后删除整个解压文件夹（包括 `.env`、`.zhiframe` 和 `.venv`）。升级请解压到新目录，先备份旧目录中的本机资料和配置；不要用覆盖安装或复制旧数据库试探迁移。平台入口仅记录点击，不接收你本机的资料、任务成功数、用量或生成结果。

## 已实际验收的平台

公开主分支的基础安装、预制示例和文件导出已在 macOS / Apple Silicon、Python 3.15.2 上验收。已有 Python 3.12 环境也完成了基础兼容检查。Windows 和 Linux 实机仍待验收。
