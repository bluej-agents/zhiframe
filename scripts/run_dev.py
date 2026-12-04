"""Run 知象 on loopback and announce readiness only after listening."""
from pathlib import Path
import argparse
import errno
import socket
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main():
    parser = argparse.ArgumentParser(description="在本机启动知象；保留此终端窗口，按 Ctrl+C 停止。")
    parser.add_argument("--port", type=int, default=8877)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口必须是 1 到 65535 的整数。")
    import uvicorn

    # Reserve this socket through startup instead of checking and releasing it.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if sys.platform != "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", args.port))
            listener.listen(128)
        except OSError as error:
            if error.errno in (errno.EADDRINUSE, 10048):
                alternative = args.port + 1 if args.port < 65535 else 8877
                print(f"知象没有启动：端口 {args.port} 已被占用。不会关闭占用它的程序。", file=sys.stderr)
                starter = f".\\start-windows.cmd --port {alternative}" if sys.platform == "win32" else f"sh start-macos.command --port {alternative}"
                print(f"请在知象文件夹运行：{starter}\n若该端口也被占用，可继续换一个端口；启动成功后使用终端显示的新网址。", file=sys.stderr)
            else:
                print("知象没有启动：无法监听本机端口，请检查系统权限或换一个端口。", file=sys.stderr)
            return 1
        listener.setblocking(False)
        server = uvicorn.Server(uvicorn.Config("zhiframe.api:create_app", factory=True, host="127.0.0.1", port=args.port))
        finished = threading.Event()

        def announce():
            while not finished.wait(.05):
                if server.started:
                    print(f"\n知象已启动：http://127.0.0.1:{args.port}/zhiframe/", flush=True)
                    print("在浏览器打开上述网址，首次使用请点“设置”填写 DeepSeek Key。保留此窗口；按 Ctrl+C 停止。", flush=True)
                    return

        announcer = threading.Thread(target=announce, daemon=True)
        announcer.start()
        try:
            server.run(sockets=[listener])
        except KeyboardInterrupt:
            pass
        finally:
            finished.set()
            announcer.join(timeout=1)
        return 0 if server.started else 1


if __name__ == "__main__":
    raise SystemExit(main())
