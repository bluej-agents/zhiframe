"""Install this extracted source release without touching an existing .env."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]


def detect_system_browser() -> str | None:
    """Return an existing local Chrome/Edge executable path if present."""
    if sys.platform == "darwin":
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
    elif os.name == "nt":
        roots = [os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")]
        candidates = []
        for base in roots:
            if not base:
                continue
            candidates.extend([
                str(Path(base) / "Google/Chrome/Application/chrome.exe"),
                str(Path(base) / "Microsoft/Edge/Application/msedge.exe"),
            ])
    else:
        candidates = [p for p in (shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser")) if p]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    return None


def _ensure_env_chromium(env_path: Path, browser_path: str) -> bool:
    """Set ZHIFRAME_CHROMIUM in .env only if not already set; preserve all existing lines."""
    content = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("ZHIFRAME_CHROMIUM=") and stripped.split("=", 1)[1].strip().strip("'\""):
            return False
    quoted = f'ZHIFRAME_CHROMIUM="{browser_path}"\n'
    if content and not content.endswith("\n"):
        content += "\n"
    env_path.write_text(content + quoted, encoding="utf-8")
    if os.name != "nt":
        env_path.chmod(0o600)
    return True


def main():
    parser = argparse.ArgumentParser(description="知象本机安装；不会请求模型或配音服务")
    parser.add_argument("--with-video", action="store_true", help="同时安装动画渲染与免费语音依赖 edge-tts（需先安装 Node 和 FFmpeg）")
    parser.add_argument("--with-voice", action="store_true", help="单独安装免费免 Key 语音依赖 edge-tts（--with-video 已自动包含）")
    parser.add_argument("--download-chromium", action="store_true", help="即使本机已有 Chrome/Edge 也强制下载 Playwright Chromium")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        raise SystemExit("需要 Python 3.11 或以上；新安装请按 README.md 使用 Python 3.15。")
    os.chdir(ROOT)
    env = ROOT / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("第 1/3 步：正在创建知象自己的运行环境……", flush=True)
        # Use symlinks on POSIX so standalone CPython builds (e.g. uv) resolve libpython cleanly.
        venv.EnvBuilder(with_pip=True, symlinks=(os.name != "nt")).create(env)
    else:
        print("第 1/3 步：继续使用本目录已有的运行环境，不覆盖资料或 Key。", flush=True)
    print("第 2/3 步：正在下载和安装依赖，请保持联网；首次可能需要几分钟……", flush=True)
    subprocess.run([str(python), "-m", "pip", "install", "-r", "requirements.lock"], check=True)
    # Editable source install keeps web/ and renderer scripts next to src/.
    subprocess.run([str(python), "-m", "pip", "install", "-e", ".", "--no-deps"], check=True)
    if args.with_voice or args.with_video:
        print("正在安装免费免 Key 语音依赖 edge-tts……", flush=True)
        subprocess.run([str(python), "-m", "pip", "install", "edge-tts>=6.1"], check=True)
    print("第 3/3 步：准备本机设置……", flush=True)
    env_file = ROOT / ".env"
    try:
        with env_file.open("x", encoding="utf-8") as stream:
            stream.write((ROOT / ".env.example").read_text(encoding="utf-8"))
        if os.name != "nt":
            env_file.chmod(0o600)
    except FileExistsError:
        print("保留已有本机 .env；不会覆盖 Key。")
    if args.with_video:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            raise SystemExit("基础安装完成；请先安装 Node.js 24 LTS，再重试 --with-video。")
        subprocess.run([npm, "ci"], check=True)
        browser = None if args.download_chromium else detect_system_browser()
        if browser:
            if _ensure_env_chromium(env_file, browser):
                print(f"检测到本机浏览器：{browser}，已写入 .env 复用，跳过 Chromium 下载。", flush=True)
            else:
                print("保留 .env 中已配置的 ZHIFRAME_CHROMIUM，跳过 Chromium 下载。", flush=True)
        else:
            subprocess.run([npm, "exec", "--", "playwright", "install", "chromium"], check=True)
        subprocess.run([str(python), "scripts/check_local.py", "--video"], check=True)
    print("安装完成。下一步：Windows 双击 start-windows.cmd；Mac 在终端运行 sh start-macos.command。")
    print("看到“知象已启动”后打开对应网址，再点“设置”配置大模型（DeepSeek / 通义千问 / 智谱 GLM / Kimi / OpenAI / Gemini / Ollama 等）。保存设置不会请求模型。")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        raise SystemExit("安装未完成。请查看上方依赖错误，检查网络后重试；已有本机资料和 Key 不会被删除。") from None
    except OSError:
        raise SystemExit("无法完成安装。请把源码完整解压到自己可写的文件夹，检查磁盘空间和文件权限，再重试。不要删除已有 .env 或资料。") from None
