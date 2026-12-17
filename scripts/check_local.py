"""Non-networking readiness check for an extracted local release."""
import argparse
import asyncio
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", action="store_true")
    args = parser.parse_args()
    from zhiframe.config import get_settings
    from zhiframe.animation import FlowRenderer, command
    import fastapi, docx, pypdf, pptx
    config = get_settings()
    print(f"Python {sys.version.split()[0]}：基础依赖可用。")
    print("模型 Key：" + ("已填写（未验证账户或余额）" if config.model_ready else "未填写，请启动后打开设置。"))
    if args.video:
        await FlowRenderer(config).check()
        encoders = await command(config.ffmpeg_binary, "-encoders", timeout=10)
        if b"libx264" not in encoders:
            raise SystemExit("FFmpeg 缺少 libx264 编码器。")
        print("Node、Playwright 浏览器、FFmpeg/libx264、FFprobe：就绪。")
    print("检查没有请求模型或语音服务。")


if __name__ == "__main__":
    from zhiframe.errors import ProductError
    try:
        asyncio.run(main())
    except ProductError:
        raise SystemExit("动画依赖未就绪。请按安装说明配置 Node、浏览器、FFmpeg 和 FFprobe。") from None
