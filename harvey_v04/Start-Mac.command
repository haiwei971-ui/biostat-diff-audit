#!/bin/bash
set -eu
cd "$(dirname "$0")"
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3,10))' 2>/dev/null; then
  echo "请先安装 Python 3.10 或更高版本，再重新打开此文件。"
  exit 1
fi
exec python3 -I Harvey-Review.pyz
