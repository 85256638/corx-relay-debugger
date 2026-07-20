#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv"

if [[ ! -x "$VENV/bin/python" || ! -f "$VENV/.corx-install-ok" ]]; then
  echo "尚未完整安装。请运行：bash scripts/install_ubuntu.sh" >&2
  exit 1
fi

if ! "$VENV/bin/python" -c 'import PySide6, corx_relay_tool' >/dev/null 2>&1; then
  echo "虚拟环境不完整。请重新运行：bash scripts/install_ubuntu.sh" >&2
  exit 1
fi

if ! bash "$ROOT/scripts/check_ubuntu_gui.sh" --auto-install; then
  exit 1
fi

exec "$VENV/bin/python" -m corx_relay_tool "$@"
