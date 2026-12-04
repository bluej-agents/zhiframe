"""Run the private, local-only 知象 prototype."""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8877)
    args = parser.parse_args()
    import uvicorn
    print(f"知象本地预览：http://127.0.0.1:{args.port}/zhiframe/", flush=True)
    uvicorn.run("zhiframe.api:create_app", factory=True, host="127.0.0.1", port=args.port)
