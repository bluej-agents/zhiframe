#!/bin/sh
cd -- "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo '请先按 README.md 安装依赖。'
  exit 1
fi
exec .venv/bin/python scripts/run_dev.py "$@"
