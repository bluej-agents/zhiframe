# 知象 · 本地体验版

上传 PDF、Word DOCX 或 TXT，提炼并对照原文核对重点，确认后预览思维导图、下载讲解文案或无声动画。由 bluej 制作，源码采用 MIT；第三方资料许可见 `THIRD_PARTY_NOTICES`。

这是需要安装依赖的源码体验包，不是双击即用的桌面安装器。当前不提供注册或云端资料同步。

## 1. 下载并解压

从 [FuseIntellect 的知象下载与安装页](https://fuseintellect.com/zhiframe/) 获取正式提供的版本 ZIP。解压全部文件到自己可写的文件夹，例如“文稿/知象”或 `C:\Apps\zhiframe`。不要在 ZIP 预览窗口里直接运行文件，不要将文件夹放到共享网盘或公开目录。

发布前该页面会明确显示“暂未开放下载”；不要将私有开发仓库的源码链接当成下载地址。下载开放后，请核对页面给出的 SHA256：Mac 终端使用 `shasum -a 256 下载文件.zip`，Windows PowerShell 使用 `Get-FileHash 下载文件.zip -Algorithm SHA256`。

## 2. 安装基础依赖

先安装 [Python 3.12](https://www.python.org/downloads/)（选择对应系统的受支持版本；本版实际验收 3.12）。Windows 安装时勾选 “Add python.exe to PATH”，并安装 Python Launcher。Mac 安装后重新打开终端。安装需要联网下载依赖；不需要 Git、Docker 或管理员方式启动知象。

打开解压后的知象文件夹：Windows 在空白处右键“在终端中打开”；Mac 在终端输入 `cd `（注意空格），把该文件夹拖入终端后回车。然后运行：

Mac：

```sh
python3.12 scripts/install_local.py
```

Windows PowerShell：

```powershell
py -3.12 scripts/install_local.py
```

等到显示“安装完成”。脚本在当前文件夹创建 `.venv` 并安装锁定依赖，首次创建空 Key 的 `.env`；再次运行不会覆盖已有 `.env`。Linux 可参考 Mac 的 Python 命令，但本版本未在 Linux 实机验收。

## 3. 启动和配置自己的 Key

Mac 在该文件夹的终端运行：

```sh
sh start-macos.command
```

Windows 双击 `start-windows.cmd`；也可在 PowerShell 运行：

```powershell
.\start-windows.cmd
```

保留这个终端窗口，浏览器打开 [本机知象](http://127.0.0.1:8877/zhiframe/)，点击右上角“设置”。填入你自己的 DeepSeek API Key，模型名称按账户实际可用模型填写，然后点击“保存设置”。保存本身不请求模型；“已配置”只表示填过 Key，不保证有效或有额度。

也可编辑解压目录里的 `.env`（Mac 用 `open -a TextEdit .env`，Windows 用 `notepad .env`），示例仅为占位，不能直接使用：

```dotenv
DEEPSEEK_API_KEY=YOUR_DEEPSEEK_API_KEY
DEEPSEEK_MODEL=YOUR_ACCOUNT_MODEL_ID
ZHIFRAME_SPEECH_ENABLED=false
```

真实 Key 只保存在你本机 `.env`，请勿发到聊天、截图、Git 或共享目录。资料提炼、核对与知识分组会把所需资料文本发送给 DeepSeek，由你自己的模型账户按供应商规则计费，平台不提供免费额度或费用上限保证。不要上传无权处理的个人、客户或保密资料。模型输出仍需人工核对。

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

然后 Mac 运行 `python3.12 scripts/install_local.py --with-video`，Windows 运行 `py -3.12 scripts/install_local.py --with-video`。脚本安装 Playwright 和 Chromium，并检查浏览器、编码器；浏览器下载可能较大，需要网络和磁盘空间。Linux 的浏览器系统库需自行按 Playwright 官方说明配置，本版未在 Linux 验收。

工具没有加入 Path 时，可在本机 `.env` 填写 `ZHIFRAME_NODE`、`ZHIFRAME_FFMPEG`、`ZHIFRAME_FFPROBE` 的完整路径；已有 Chrome 也可用 `ZHIFRAME_CHROMIUM` 指定其可执行文件。路径含空格时用双引号。不要直接改源码或分享这些本机路径。

动画为 720p / 30fps，逐步展示全部确认重点；最多 12 条、2400 讲解字符、600 秒，超限会提示，不静默删减。当前无声导出使用原确认顺序，不是知识分组版；制作进度来自实际本机任务。速度取决于自己电脑。

## 6. 配音目前支持到哪里

你可以不配音，也可以导出文案和无声视频后自行录音、剪辑。设置页可填自己的 MiniMax API Key、模型、音色与语速；只有启用并勾选费用确认后主动试听才请求语音服务，由你的 MiniMax API 账户计费。海螺网页积分与 API 额度不能当成同一余额。

**此版尚未接通任意资料的完整在线配音生成。** 设置和短句试听可用不代表已能为整份资料自动配音；已有完整配音演示需要独立导入的音轨，本下载包不包含这些音轨。主流程请使用“讲解文案与无配音导出”。真实供应商配音的音质和账户可用性未在本次发布验收中测试。

## 7. 停止、排错与数据

关闭服务：回到终端按 Ctrl+C；下次用相同启动文件恢复。默认仅监听本机 `127.0.0.1`，不要改为公网或通过隧道分享，当前面向可信单用户本机使用。

- 页面打不开：确认终端没有退出，再打开上述完整地址。8877 端口被占用时，Mac 运行 `sh start-macos.command --port 8878`，Windows 运行 `.\start-windows.cmd --port 8878`，浏览器也改用 8878。
- 提炼失败：核对设置中的模型名、Key、账户额度和网络；有 Key 不代表请求成功。失败时不会伪造结果。
- 基础安装失败：检查 Python 版本与网络，重试安装命令。不要删除 `.env` 解决依赖问题。
- 动画失败：在 Mac 运行 `.venv/bin/python scripts/check_local.py --video`，Windows 运行 `.venv\Scripts\python.exe scripts\check_local.py --video`。缺工具时按第 5 节配置；电脑资源不足时先使用预览与 TXT。
- PowerShell 提示禁止 npm.ps1：使用 `npm.cmd`，无需放宽系统脚本执行策略。

上传后的提取文字、草稿、确认和产物在本机 `.zhiframe/`；原上传文件不另行长期保留。这个目录可能含敏感内容，不能因为叫“本地”就认为没有落盘。删除项目可删除对应资料；卸载前先停止服务，确认不再需要后删除整个解压文件夹（包括 `.env`、`.zhiframe` 和 `.venv`）。升级请解压到新目录，先备份旧目录中的本机资料和配置；不要用覆盖安装或复制旧数据库试探迁移。平台入口仅记录点击，不接收你本机的资料、任务成功数、用量或生成结果。

## 已实际验收的平台

本版发布准备在 macOS 14.4.1 / Apple Silicon、Python 3.12 上进行独立解压目录和新虚拟环境验收；具体结果以版本随附的验收状态为准。Windows 与 Linux 尚未实机验收；提供操作指引不代表已经验证。模型和付费配音请求未纳入离线安装验收。
