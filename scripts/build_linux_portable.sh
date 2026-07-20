#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "错误：Linux 便携包必须在目标 Ubuntu 或兼容的 Linux 构建机上生成。" >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：未找到 Python 3.8 或更高版本。" >&2
  exit 1
fi
python3 - <<'PY'
import sys
if sys.version_info < (3, 8):
    raise SystemExit("错误：需要 Python 3.8 或更高版本")
PY
VERSION="$(python3 "$ROOT/tools/project_version.py")"
if ! python3 -m venv .build-venv; then
  echo "无法创建构建环境；请先安装 python3-venv。" >&2
  exit 1
fi
. .build-venv/bin/activate

export PIP_INDEX_URL="${CORX_PIP_INDEX_URL:-${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}}"
export PIP_DEFAULT_TIMEOUT="${PIP_DEFAULT_TIMEOUT:-600}"
export PIP_RETRIES="${PIP_RETRIES:-10}"
export PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_PREFER_BINARY="${PIP_PREFER_BINARY:-1}"

if python -c 'import sys; raise SystemExit(0 if sys.version_info < (3, 9) else 1)'; then
  PIP_BOOTSTRAP=('pip<25.1' 'setuptools>=69,<76' 'wheel<0.46')
else
  PIP_BOOTSTRAP=('pip' 'setuptools>=69,<76' 'wheel<0.46')
fi
python -m pip install --upgrade "${PIP_BOOTSTRAP[@]}"
python -m pip install --no-build-isolation -e '.[build]'
pyinstaller --noconfirm --clean packaging/corx-relay-debugger.spec
bash "$ROOT/scripts/stage_binary_licenses.sh" \
  "$ROOT/dist/corx-relay-debugger"

ARCH="$(uname -m)"
ARCHIVE="CORX-Relay-Debugger-linux-${ARCH}-v${VERSION}.tar.gz"
tar -czf "dist/$ARCHIVE" -C dist corx-relay-debugger
(
  cd dist
  sha256sum "$ARCHIVE" > "$ARCHIVE.sha256"
)

echo "产物：dist/$ARCHIVE"
