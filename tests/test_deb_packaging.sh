#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "SKIP: .deb 结构测试只在 Linux 运行"
  exit 0
fi
for command_name in python3 dpkg dpkg-deb ar sha256sum; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "SKIP: 缺少 $command_name"
    exit 0
  fi
done
if [[ "$(dpkg --print-architecture)" != "amd64" ]]; then
  echo "SKIP: .deb 结构测试的目标架构为 amd64"
  exit 0
fi

TMP_ROOT="$(mktemp -d)"
cleanup() {
  if [[ -n "${TMP_ROOT:-}" && -d "$TMP_ROOT" ]]; then
    rm -rf -- "$TMP_ROOT"
  fi
}
trap cleanup EXIT

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

assert_file() {
  [[ -f "$1" ]] || fail "缺少文件：$1"
}

assert_contains() {
  local file="$1" expected="$2"
  grep -Fq -- "$expected" "$file" \
    || fail "$(basename "$file") 缺少：$expected"
}

FAKE_PORTABLE="$TMP_ROOT/fake onedir"
OUTPUT_DIR="$TMP_ROOT/output"
BUILD_DIR="$TMP_ROOT/build"
mkdir -p "$FAKE_PORTABLE/_internal/PySide6/Qt/plugins/platforms" "$OUTPUT_DIR"
printf '#!/bin/sh\nexit 0\n' > "$FAKE_PORTABLE/corx-relay-debugger"
chmod 0755 "$FAKE_PORTABLE/corx-relay-debugger"
printf 'fake Qt plugin\n' \
  > "$FAKE_PORTABLE/_internal/PySide6/Qt/plugins/platforms/libqxcb.so"
printf 'fixture CPython license\n' > "$TMP_ROOT/python-copyright"
printf 'fixture PyInstaller Bootloader Exception\n' \
  > "$TMP_ROOT/pyinstaller-copying"

CORX_PORTABLE_DIR="$FAKE_PORTABLE" \
CORX_DEB_OUTPUT_DIR="$OUTPUT_DIR" \
CORX_DEB_BUILD_DIR="$BUILD_DIR" \
CORX_PYTHON_COPYRIGHT="$TMP_ROOT/python-copyright" \
CORX_PYINSTALLER_LICENSE="$TMP_ROOT/pyinstaller-copying" \
  bash "$PROJECT_ROOT/scripts/build_deb.sh" > "$TMP_ROOT/build.log"

VERSION="$(python3 "$PROJECT_ROOT/tools/project_version.py")"
DEB_NAME="corx-relay-debugger_${VERSION}-1_amd64.deb"
DEB_PATH="$OUTPUT_DIR/$DEB_NAME"
assert_file "$DEB_PATH"
assert_file "$DEB_PATH.sha256"

(
  cd "$OUTPUT_DIR"
  sha256sum -c "$DEB_NAME.sha256" >/dev/null
)
[[ "$(cut -d ' ' -f 3- "$DEB_PATH.sha256")" == "$DEB_NAME" ]] \
  || fail "SHA-256 文件必须只记录产物 basename"

ARCHIVE_MEMBERS="$(ar t "$DEB_PATH")"
grep -Fxq 'control.tar.xz' <<< "$ARCHIVE_MEMBERS" \
  || fail "control archive 未使用 xz"
grep -Fxq 'data.tar.xz' <<< "$ARCHIVE_MEMBERS" \
  || fail "data archive 未使用 xz"

[[ "$(dpkg-deb -f "$DEB_PATH" Package)" == "corx-relay-debugger" ]] \
  || fail "Package 字段错误"
[[ "$(dpkg-deb -f "$DEB_PATH" Version)" == "$VERSION-1" ]] \
  || fail "Version 字段错误"
[[ "$(dpkg-deb -f "$DEB_PATH" Architecture)" == "amd64" ]] \
  || fail "Architecture 字段错误"
[[ "$(dpkg-deb -f "$DEB_PATH" Installed-Size)" =~ ^[0-9]+$ ]] \
  || fail "Installed-Size 必须是数字"
PACKAGE_DEPENDS="$(dpkg-deb -f "$DEB_PATH" Depends)"
for required_dependency in libxcb-cursor0 libopengl0; do
  grep -Fq "$required_dependency" <<< "$PACKAGE_DEPENDS" \
    || fail "Depends 缺少 $required_dependency"
done

EXTRACTED="$TMP_ROOT/extracted"
CONTROL="$TMP_ROOT/control"
mkdir -p "$EXTRACTED" "$CONTROL"
dpkg-deb -x "$DEB_PATH" "$EXTRACTED"
dpkg-deb -e "$DEB_PATH" "$CONTROL"

[[ -x "$EXTRACTED/usr/lib/corx-relay-debugger/corx-relay-debugger" ]] \
  || fail "onedir 可执行文件未保留"
[[ -x "$EXTRACTED/usr/bin/corx-relay-debugger" ]] \
  || fail "/usr/bin wrapper 不可执行"
assert_file "$EXTRACTED/usr/lib/corx-relay-debugger/_internal/PySide6/Qt/plugins/platforms/libqxcb.so"

DESKTOP="$EXTRACTED/usr/share/applications/corx-relay-debugger.desktop"
assert_contains "$DESKTOP" 'Exec=/usr/bin/corx-relay-debugger'
assert_contains "$DESKTOP" 'TryExec=/usr/bin/corx-relay-debugger'
assert_contains "$DESKTOP" 'Icon=network-wired'

DOC_DIR="$EXTRACTED/usr/share/doc/corx-relay-debugger"
assert_file "$DOC_DIR/changelog.gz"
assert_file "$DOC_DIR/changelog.Debian.gz"
assert_file "$DOC_DIR/copyright"
assert_file "$DOC_DIR/THIRD_PARTY_LICENSES.md"
assert_file "$DOC_DIR/THIRD_PARTY_NOTICES.md"
assert_file "$DOC_DIR/licenses/GPL-2.txt"
assert_file "$DOC_DIR/licenses/GPL-3.txt"
assert_file "$DOC_DIR/licenses/LGPL-3.txt"
assert_file "$DOC_DIR/licenses/OFL-1.1.txt"
assert_file "$DOC_DIR/licenses/Python-copyright.txt"
assert_file "$DOC_DIR/licenses/PyInstaller-COPYING.txt"
assert_file "$EXTRACTED/usr/lib/corx-relay-debugger/licenses/Python-copyright.txt"
assert_file "$EXTRACTED/usr/lib/corx-relay-debugger/licenses/PyInstaller-COPYING.txt"
LINTIAN_OVERRIDES="$EXTRACTED/usr/share/lintian/overrides/corx-relay-debugger"
assert_file "$LINTIAN_OVERRIDES"
assert_contains "$LINTIAN_OVERRIDES" 'corx-relay-debugger: embedded-library'
gzip -dc "$DOC_DIR/changelog.Debian.gz" \
  | grep -Fq "corx-relay-debugger ($VERSION-1)" \
  || fail "Debian changelog 版本错误"

[[ ! -e "$CONTROL/postinst" ]] || fail "最小包不应包含 postinst"
PACKAGE_OWNERS="$(dpkg-deb --contents "$DEB_PATH" | awk 'NF {print $2}')"
if grep -Fvxq 'root/root' <<< "$PACKAGE_OWNERS"; then
  fail "软件包文件不是 root/root 所有"
fi

echo "PASS: Debian 打包结构、依赖、版本、xz 压缩和 SHA-256 均通过"
