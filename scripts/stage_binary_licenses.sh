#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

fail() {
  echo "错误：$*" >&2
  exit 1
}

if [[ $# -ne 1 || ! -d "$1" ]]; then
  fail "用法：bash scripts/stage_binary_licenses.sh <PyInstaller onedir>"
fi

TARGET_DIR="$(cd "$1" && pwd -P)"
LICENSE_DIR="$TARGET_DIR/licenses"
mkdir -p "$LICENSE_DIR"

install -m 0644 "$ROOT/THIRD_PARTY_NOTICES.md" \
  "$LICENSE_DIR/THIRD_PARTY_NOTICES.md"
install -m 0644 "$ROOT/packaging/debian/THIRD_PARTY_LICENSES.md" \
  "$LICENSE_DIR/THIRD_PARTY_LICENSES.md"
install -m 0644 "$ROOT/src/corx_relay_tool/assets/fonts/OFL-Noto-CJK.txt" \
  "$LICENSE_DIR/OFL-1.1.txt"

for license_name in GPL-2 GPL-3 LGPL-3; do
  common_license="/usr/share/common-licenses/$license_name"
  [[ -f "$common_license" ]] \
    || fail "构建机缺少标准许可证文本：$common_license"
  install -m 0644 "$common_license" "$LICENSE_DIR/$license_name.txt"
done

PYTHON_BIN="${CORX_LICENSE_PYTHON:-python3}"
command -v "$PYTHON_BIN" >/dev/null 2>&1 \
  || fail "找不到用于许可检查的 Python：$PYTHON_BIN"
PYTHON_MINOR="$("$PYTHON_BIN" -c \
  'import sys; print("%d.%d" % sys.version_info[:2])')"
PYTHON_COPYRIGHT="${CORX_PYTHON_COPYRIGHT:-}"
if [[ -n "$PYTHON_COPYRIGHT" ]]; then
  [[ -f "$PYTHON_COPYRIGHT" ]] \
    || fail "CORX_PYTHON_COPYRIGHT 不是文件：$PYTHON_COPYRIGHT"
else
  for candidate in \
      "/usr/share/doc/python${PYTHON_MINOR}/copyright" \
      "/usr/share/doc/libpython${PYTHON_MINOR}-stdlib/copyright" \
      "/usr/share/doc/python3/copyright"; do
    if [[ -f "$candidate" ]]; then
      PYTHON_COPYRIGHT="$candidate"
      break
    fi
  done
fi
[[ -n "$PYTHON_COPYRIGHT" ]] \
  || fail "找不到 CPython ${PYTHON_MINOR} 的系统版权许可文件"
install -m 0644 "$PYTHON_COPYRIGHT" "$LICENSE_DIR/Python-copyright.txt"

PYINSTALLER_LICENSE="${CORX_PYINSTALLER_LICENSE:-}"
if [[ -n "$PYINSTALLER_LICENSE" ]]; then
  [[ -f "$PYINSTALLER_LICENSE" ]] \
    || fail "CORX_PYINSTALLER_LICENSE 不是文件：$PYINSTALLER_LICENSE"
elif [[ -f "$LICENSE_DIR/PyInstaller-COPYING.txt" ]]; then
  PYINSTALLER_LICENSE="$LICENSE_DIR/PyInstaller-COPYING.txt"
else
  PYINSTALLER_LICENSE="$("$PYTHON_BIN" - <<'PY'
from importlib import metadata
from pathlib import Path

try:
    distribution = metadata.distribution("pyinstaller")
except metadata.PackageNotFoundError:
    raise SystemExit(0)

for item in distribution.files or ():
    path = Path(distribution.locate_file(item))
    name = path.name.lower()
    if path.is_file() and ("copying" in name or "license" in name):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "bootloader exception" in text.lower():
            print(path)
            break
PY
)"
fi
[[ -n "$PYINSTALLER_LICENSE" && -f "$PYINSTALLER_LICENSE" ]] \
  || fail "找不到包含 Bootloader Exception 的 PyInstaller 许可文件"
if [[ "$PYINSTALLER_LICENSE" != "$LICENSE_DIR/PyInstaller-COPYING.txt" ]]; then
  install -m 0644 "$PYINSTALLER_LICENSE" \
    "$LICENSE_DIR/PyInstaller-COPYING.txt"
fi

echo "许可文件已写入：$LICENSE_DIR"
