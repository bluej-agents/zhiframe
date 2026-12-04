# 知象 · 本地体验版

上传 PDF、Word DOCX 或 TXT，提炼并对照原文核对重点，确认后预览思维导图、下载讲解文案或无声动画。由 bluej 制作，源码采用 MIT；第三方资料许可见 `THIRD_PARTY_NOTICES`。

这是需要安装依赖的源码体验包，不是双击即用的桌面安装器。当前不提供注册或云端资料同步。

## 1. 下载并解压

打开 [知象公开 GitHub 仓库](https://github.com/bluej-agents/zhiframe)，点击绿色的 **Code → Download ZIP**，解压全部文件。如果你已经下载并解压，就直接进入下一步，不需要返回网站重新下载。

把文件放到自己可写的文件夹，例如 Mac 的“文稿/知象”或 Windows 的 `C:\Apps\zhiframe`。进入后应能看到 `scripts` 文件夹和 `start-macos.command`、`start-windows.cmd`。不要在 ZIP 预览窗口里运行，不要放在公开或共享目录。

需要固定版本时，可从 [Releases](https://github.com/bluej-agents/zhiframe/releases) 下载版本源码 ZIP。GitHub 的 Code ZIP 跟随主分支，Release ZIP 是固定版本，两者校验码不能混用；普通安装不需要操作 SHA256。

## 2. 安装运行环境和知象

先完成基础安装，就可以提炼、核对、看思维导图和下载文案。**现在不需要安装 Node、FFmpeg，也不需要配置配音 Key。**

新安装统一使用 **Python 3.15**。打开 [Python 3.15.2 官方下载页](https://www.python.org/downloads/release/python-3152/)，滚动到 **Files**，按系统选安装包，不要选择 Source release 或 embeddable package。

### Mac

1. 在上述页面选择 **macOS installer**，下载 `.pkg` 后按向导安装。
2. 打开“终端”（可用 Spotlight 搜索），运行 `python3.15 --version`，应看到 `Python 3.15.x`。如果找不到命令，关闭并重新打开终端；仍失败请先确认安装完成，不要跳过检查。
3. 在终端输入 `cd `（后面有一个空格），把解压后的知象文件夹拖进终端，按回车。
4. 复制运行下面一行：

```sh
python3.15 scripts/install_local.py
```

### Windows

1. 在上述页面选择 **Windows installer (64-bit)**，下载 `.exe` 后安装；ARM 电脑选 ARM64 版本。勾选 **Add python.exe to PATH**，保留安装器提供的启动器选项。
2. 重新打开 PowerShell，运行 `py -3.15 --version`，应看到 `Python 3.15.x`。若没有 `py`，先运行 `python --version`；确认它是 3.15 后，可把下面命令的 `py -3.15` 换成 `python`。
3. 完整解压 ZIP。在知象文件夹的空白处右键，选择“在终端中打开”。
4. 复制运行下面一行：

```powershell
py -3.15 scripts/install_local.py
```

安装需要联网下载依赖，可能需要几分钟。等到出现 **“安装完成。下一步……”**，再启动。出现“安装未完成”时请保留错误信息，按下方排错说明处理；不要把 Key 填进终端。

脚本只在知象文件夹里建立 `.venv` 和空 Key 的 `.env`；重复执行会保留已有配置和资料。安装不需要 Git、Docker，也不要求以管理员身份运行知象。已有 Python 3.12 环境可继续使用，基础兼容已回归；升级到新运行环境请解压到新文件夹，不覆盖正在使用的 `.venv` 或复制旧数据库试探迁移。Linux 可参考 Mac 的 Python 命令，但本版本未在 Linux 实机验收。

## 3. 启动，再填写自己的模型 Key

### 启动

Mac 在刚才的终端运行：

```sh
sh start-macos.command
```

Windows 双击 `start-windows.cmd`；或在该文件夹的 PowerShell 运行：

```powershell
.\start-windows.cmd
```

看到 **“知象已启动”** 后，把终端显示的完整网址复制到浏览器，通常是 `http://127.0.0.1:8877/zhiframe/`。这个地址是你自己的电脑，与 FuseIntellect 的介绍网页不同。保留终端窗口，关闭它会停止服务。

如果提示端口被占用，不要关闭不认识的程序；按提示改用其他端口，例如 Mac 运行 `sh start-macos.command --port 8878`，Windows 运行 `.\start-windows.cmd --port 8878`，然后使用新显示的网址。下次启动仍使用相同命令即可。

### 首次配置 DeepSeek Key

1. 在本机知象页面点击 **“去配置 DeepSeek Key”** 或右上角 **“设置”**。
2. 打开 [DeepSeek 开放平台的 API Keys 页面](https://platform.deepseek.com/api_keys)，登录你的账户，在 API Keys 中创建并复制自己的 Key。API 账户需要有可用额度；聊天会员或网页登录成功不代表 API 有额度。
3. 回到知象，直接把 Key 粘贴到 **DeepSeek API Key** 输入框，模型名称先保留默认 `deepseek-flash`。
4. 点击紧接在模型区域下方的 **“保存本机设置”**。看到“已保存到本机”后，点击 **“返回资料”**，再点“选择资料”上传。

**保存设置不会请求模型或扣费，不验证 Key 是否有效、账户余额是否足够。** 真正点击提炼、核对或整理分组后才会请求供应商，由你自己的 DeepSeek API 账户计费。模型输出仍需人工核对。

Key 只保存在这台电脑的 `.env`，保存后输入框会清空以避免回显，已有 Key 会保留；重启后不用重复填写。以后替换或清除已有 Key 时，再选择相应操作。配音设置默认折叠，可以先跳过。

不要把 Key 发到聊天、截图或 Git。不要上传无权处理的个人、客户或保密资料；模型请求会把所需文本发给 DeepSeek。

如需手动配置，可编辑解压目录里的 `.env`。以下只是占位示例，不是可用 Key：

```dotenv
DEEPSEEK_API_KEY=YOUR_DEEPSEEK_API_KEY
DEEPSEEK_MODEL=deepseek-flash
ZHIFRAME_SPEECH_ENABLED=false
```

## 4. 开始使用

1. 点击“选择资料”，上传一份 PDF / DOCX / TXT；不超过 8 MB，PDF 不超过 100 页，提取文字不超过 8 万字符。扫描 PDF 不支持，旧 `.doc` 请另存为 `.docx`。
2. 点击“提炼重点”，等待处理；从内容目录逐条检查，点引用看原文，必要时修改并保存。
3. 点击“核对内容”查看疑点和依据；核对不是独立事实查证。修正后保存、重新核对，再“确认内容”。修改正文后旧确认会失效。
4. 点击“预览这份资料的思维导图”；可另行点击“预览知识分组”并主动整理（会调用模型）。
5. 点击“讲解文案与无配音导出”，下载 TXT，供自己配音；安装下一节的动画依赖后，可生成、预览并下载无声 MP4。视频按确认正文制作，不会自动跟随你单独修改的讲解文案。

附带虚构中文资料 `examples/stage-1/reading-corner.txt` 和有署名许可的英文整理资料 `examples/stage-1/snake-and-beats-en.txt`。中文、英文可用于提炼测试，但提炼质量由资料、账户模型与人工核对共同决定。

## 5. 可选：导出动画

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

动画为 720p / 30fps，逐步展示全部确认重点；最多 12 条、2400 讲解字符、600 秒，超限会提示，不静默删减。当前无声导出使用原确认顺序，不是知识分组版；制作进度来自实际本机任务。速度取决于自己电脑。

## 6. 配音目前支持到哪里

你可以不配音，也可以导出文案和无声视频后自行录音、剪辑。设置页可填自己的 MiniMax API Key、模型、音色与语速；只有启用并勾选费用确认后主动试听才请求语音服务，由你的 MiniMax API 账户计费。海螺网页积分与 API 额度不能当成同一余额。

**此版尚未接通任意资料的完整在线配音生成。** 设置和短句试听可用不代表已能为整份资料自动配音；已有完整配音演示需要独立导入的音轨，本下载包不包含这些音轨。主流程请使用“讲解文案与无配音导出”。真实供应商配音的音质和账户可用性未在本次发布验收中测试。

## 7. 停止、排错与数据

关闭服务：回到终端按 Ctrl+C；下次用相同启动文件恢复。默认仅监听本机 `127.0.0.1`，不要改为公网或通过隧道分享，当前面向可信单用户本机使用。

- 页面打不开：确认终端没有退出，再打开上述完整地址。8877 端口被占用时，Mac 运行 `sh start-macos.command --port 8878`，Windows 运行 `.\start-windows.cmd --port 8878`，浏览器也改用 8878。
- 提炼失败：核对设置中的模型名、Key、账户额度和网络；有 Key 不代表请求成功。失败时不会伪造结果。
- 找不到 `scripts/install_local.py`：当前终端不在解压后的知象文件夹；重新执行进入文件夹的步骤，不要只把 ZIP 改名。
- 基础安装失败：检查 `python3.15 --version`（Windows 为 `py -3.15 --version`）及网络，重试安装命令。下载超时、代理或证书错误请保留终端提示，勿关闭证书校验或使用不明镜像。
- Mac 官方 Python 安装器出现 `CERTIFICATE_VERIFY_FAILED`：打开“应用程序 → Python 3.15 → Install Certificates.command”，完成证书安装后重试；Homebrew 等其他来源按其安装说明处理。
- 已保存但 Key 输入框为空：这是防回显设计，看“已配置 · 尚未联网验证”状态即可；不要因为输入框为空反复申请新 Key。不要删除 `.env` 解决依赖问题。
- 动画失败：在 Mac 运行 `.venv/bin/python scripts/check_local.py --video`，Windows 运行 `.venv\Scripts\python.exe scripts\check_local.py --video`。缺工具时按第 5 节配置；电脑资源不足时先使用预览与 TXT。
- PowerShell 提示禁止 npm.ps1：使用 `npm.cmd`，无需放宽系统脚本执行策略。

上传后的提取文字、草稿、确认和产物在本机 `.zhiframe/`；原上传文件不另行长期保留。这个目录可能含敏感内容，不能因为叫“本地”就认为没有落盘。删除项目可删除对应资料；卸载前先停止服务，确认不再需要后删除整个解压文件夹（包括 `.env`、`.zhiframe` 和 `.venv`）。升级请解压到新目录，先备份旧目录中的本机资料和配置；不要用覆盖安装或复制旧数据库试探迁移。平台入口仅记录点击，不接收你本机的资料、任务成功数、用量或生成结果。

## 已实际验收的平台

本版发布准备在 macOS 14.4.1 / Apple Silicon、Python 3.15.2 上进行独立解压目录和新虚拟环境验收，Python 3.12.16 另作基础兼容回归；具体结果以版本随附的验收状态为准。Windows 与 Linux 尚未实机验收；提供操作指引不代表已经验证。模型和付费配音请求未纳入离线安装验收。
