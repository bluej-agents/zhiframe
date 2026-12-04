"""Install this extracted source release without touching an existing .env."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description="知象本机安装；不会请求模型或配音服务")
    parser.add_argument("--with-video", action="store_true", help="同时安装动画渲染依赖（需先安装 Node 和 FFmpeg）")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        raise SystemExit("需要 Python 3.11 或以上；新安装请按 README.md 使用 Python 3.15。")
    os.chdir(ROOT)
    env = ROOT / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("第 1/3 步：正在创建知象自己的运行环境……", flush=True)
        venv.EnvBuilder(with_pip=True).create(env)
    else:
        print("第 1/3 步：继续使用本目录已有的运行环境，不覆盖资料或 Key。", flush=True)
    print("第 2/3 步：正在下载和安装依赖，请保持联网；首次可能需要几分钟……", flush=True)
    subprocess.run([str(python), "-m", "pip", "install", "-r", "requirements.lock"], check=True)
    # Editable source install keeps web/ and renderer scripts next to src/.
    subprocess.run([str(python), "-m", "pip", "install", "-e", ".", "--no-deps"], check=True)
    print("第 3/3 步：准备本机设置……", flush=True)
    try:
        with (ROOT / ".env").open("x", encoding="utf-8") as stream:
            stream.write((ROOT / ".env.example").read_text(encoding="utf-8"))
        if os.name != "nt":
            (ROOT / ".env").chmod(0o600)
    except FileExistsError:
        print("保留已有本机 .env；不会覆盖 Key。")
    if args.with_video:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            raise SystemExit("基础安装完成；请先安装 Node.js 24 LTS，再重试 --with-video。")
        subprocess.run([npm, "ci"], check=True)
        subprocess.run([npm, "exec", "--", "playwright", "install", "chromium"], check=True)
        subprocess.run([str(python), "scripts/check_local.py", "--video"], check=True)
    print("安装完成。下一步：Windows 双击 start-windows.cmd；Mac 在终端运行 sh start-macos.command。")
    print("看到“知象已启动”后打开对应网址，再点“设置”填写自己的 DeepSeek API Key。保存设置不会请求模型。")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        raise SystemExit("安装未完成。请查看上方依赖错误，检查网络后重试；已有本机资料和 Key 不会被删除。") from None
    except OSError:
        raise SystemExit("无法完成安装。请把源码完整解压到自己可写的文件夹，检查磁盘空间和文件权限，再重试。不要删除已有 .env 或资料。") from None
