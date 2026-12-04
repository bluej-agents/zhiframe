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
        raise SystemExit("需要 Python 3.11 或以上；推荐已验收的 Python 3.12。")
    os.chdir(ROOT)
    env = ROOT / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(env)
    subprocess.run([str(python), "-m", "pip", "install", "-r", "requirements.lock"], check=True)
    # Editable source install keeps web/ and renderer scripts next to src/.
    subprocess.run([str(python), "-m", "pip", "install", "-e", ".", "--no-deps"], check=True)
    try:
        with (ROOT / ".env").open("x", encoding="utf-8") as stream:
            stream.write((ROOT / ".env.example").read_text(encoding="utf-8"))
        if os.name != "nt":
            (ROOT / ".env").chmod(0o600)
    except FileExistsError:
        print("保留已有本机 .env；不会覆盖 Key。")
    if args.with_video:
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit("基础安装完成；请先安装 Node.js 24 LTS，再重试 --with-video。")
        subprocess.run([npm, "ci"], check=True)
        subprocess.run([npm, "exec", "--", "playwright", "install", "chromium"], check=True)
        subprocess.run([str(python), "scripts/check_local.py", "--video"], check=True)
    print("安装完成。Windows 双击 start-windows.cmd；Mac 在终端运行 sh start-macos.command。")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        raise SystemExit("安装未完成。请查看上方依赖错误，检查网络后重试；已有本机资料和 Key 不会被删除。") from None
