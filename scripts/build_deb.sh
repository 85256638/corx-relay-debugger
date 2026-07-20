#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

fail() {
  echo "错误：$*" >&2
  exit 1
}

if [[ "$(uname -s)" != "Linux" ]]; then
  fail ".deb 必须在 Ubuntu 20.04 amd64 或兼容的 Linux 构建环境中生成"
fi

for command_name in python3 dpkg dpkg-deb gzip install sed du sha256sum mktemp stat date; do
  command -v "$command_name" >/dev/null 2>&1 \
    || fail "缺少构建命令：$command_name"
done

ARCH="$(dpkg --print-architecture)"
[[ "$ARCH" == "amd64" ]] \
  || fail "当前架构为 $ARCH；此发布脚本只构建 Ubuntu 20.04 amd64 软件包"

VERSION="$(python3 "$ROOT/tools/project_version.py")"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] \
  || fail "tools/project_version.py 返回了无效版本：$VERSION"

REVISION="${CORX_DEB_REVISION:-1}"
[[ "$REVISION" =~ ^[1-9][0-9]*$ ]] \
  || fail "CORX_DEB_REVISION 必须是正整数"

if [[ -n "${CORX_PORTABLE_DIR:-}" ]]; then
  [[ -d "$CORX_PORTABLE_DIR" ]] \
    || fail "CORX_PORTABLE_DIR 不是目录：$CORX_PORTABLE_DIR"
  PORTABLE_DIR="$(cd "$CORX_PORTABLE_DIR" && pwd -P)"
else
  bash "$ROOT/scripts/build_linux_portable.sh"
  PORTABLE_DIR="$ROOT/dist/corx-relay-debugger"
fi

[[ -x "$PORTABLE_DIR/corx-relay-debugger" ]] \
  || fail "PyInstaller onedir 缺少可执行入口：$PORTABLE_DIR/corx-relay-debugger"
[[ -d "$PORTABLE_DIR/_internal" ]] \
  || fail "PyInstaller onedir 缺少 _internal 目录：$PORTABLE_DIR/_internal"

OUTPUT_DIR="${CORX_DEB_OUTPUT_DIR:-$ROOT/dist}"
BUILD_PARENT="${CORX_DEB_BUILD_DIR:-$ROOT/build/deb}"
mkdir -p "$OUTPUT_DIR" "$BUILD_PARENT"
OUTPUT_DIR="$(cd "$OUTPUT_DIR" && pwd -P)"
BUILD_PARENT="$(cd "$BUILD_PARENT" && pwd -P)"

STAGE="$(mktemp -d "$BUILD_PARENT/package.XXXXXX")"
cleanup() {
  if [[ -n "${STAGE:-}" && -d "$STAGE" ]]; then
    rm -rf -- "$STAGE"
  fi
}
trap cleanup EXIT

mkdir -p \
  "$STAGE/DEBIAN" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/lib/corx-relay-debugger" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/doc/corx-relay-debugger/licenses" \
  "$STAGE/usr/share/lintian/overrides"

cp -a -- "$PORTABLE_DIR/." "$STAGE/usr/lib/corx-relay-debugger/"
CORX_LICENSE_PYTHON=python3 \
  bash "$ROOT/scripts/stage_binary_licenses.sh" \
  "$STAGE/usr/lib/corx-relay-debugger"
find "$STAGE/usr/lib/corx-relay-debugger" -type f \
  \( -name '*.so' -o -name '*.so.*' \) -exec chmod 0644 {} +
install -m 0755 "$ROOT/packaging/debian/corx-relay-debugger" \
  "$STAGE/usr/bin/corx-relay-debugger"
install -m 0644 "$ROOT/packaging/corx-relay-debugger.desktop" \
  "$STAGE/usr/share/applications/corx-relay-debugger.desktop"
install -m 0644 "$ROOT/packaging/debian/lintian-overrides" \
  "$STAGE/usr/share/lintian/overrides/corx-relay-debugger"

DOC_DIR="$STAGE/usr/share/doc/corx-relay-debugger"
gzip -n -9 -c "$ROOT/CHANGELOG.md" > "$DOC_DIR/changelog.gz"

BUILD_EPOCH="${SOURCE_DATE_EPOCH:-}"
if [[ -z "$BUILD_EPOCH" ]] \
    && command -v git >/dev/null 2>&1 \
    && git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  BUILD_EPOCH="$(git -C "$ROOT" log -1 --format=%ct)"
fi
if [[ -z "$BUILD_EPOCH" ]]; then
  BUILD_EPOCH="$(stat -c %Y "$ROOT/CHANGELOG.md")"
fi
[[ "$BUILD_EPOCH" =~ ^[0-9]+$ ]] \
  || fail "SOURCE_DATE_EPOCH 必须是 Unix 时间戳"
DEBIAN_DATE="$(LC_ALL=C date --utc --date="@$BUILD_EPOCH" \
  '+%a, %d %b %Y %H:%M:%S +0000')"
{
  printf 'corx-relay-debugger (%s-%s) unstable; urgency=medium\n\n' \
    "$VERSION" "$REVISION"
  printf '  * Build upstream release %s for Ubuntu 20.04 amd64.\n\n' \
    "$VERSION"
  printf ' -- CORX Relay Debugger maintainers <%s>  %s\n' \
    '85256638@users.noreply.github.com' "$DEBIAN_DATE"
} | gzip -n -9 > "$DOC_DIR/changelog.Debian.gz"

install -m 0644 "$ROOT/packaging/debian/copyright" "$DOC_DIR/copyright"
install -m 0644 "$ROOT/packaging/debian/THIRD_PARTY_LICENSES.md" \
  "$DOC_DIR/THIRD_PARTY_LICENSES.md"
install -m 0644 "$ROOT/THIRD_PARTY_NOTICES.md" "$DOC_DIR/THIRD_PARTY_NOTICES.md"
cp -a -- "$STAGE/usr/lib/corx-relay-debugger/licenses/." \
  "$DOC_DIR/licenses/"

if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate \
    "$STAGE/usr/share/applications/corx-relay-debugger.desktop"
fi

INSTALLED_SIZE="$(du -sk "$STAGE/usr" | awk '{total += $1} END {print total}')"
[[ "$INSTALLED_SIZE" =~ ^[0-9]+$ ]] || fail "无法计算 Installed-Size"

sed \
  -e "s/@VERSION@/$VERSION/g" \
  -e "s/@REVISION@/$REVISION/g" \
  -e "s/@ARCH@/$ARCH/g" \
  -e "s/@INSTALLED_SIZE@/$INSTALLED_SIZE/g" \
  "$ROOT/packaging/debian/control.in" > "$STAGE/DEBIAN/control"
chmod 0644 "$STAGE/DEBIAN/control"

DEB_NAME="corx-relay-debugger_${VERSION}-${REVISION}_${ARCH}.deb"
DEB_PATH="$OUTPUT_DIR/$DEB_NAME"
rm -f -- "$DEB_PATH" "$DEB_PATH.sha256"
dpkg-deb -Zxz --root-owner-group --build "$STAGE" "$DEB_PATH"

(
  cd "$OUTPUT_DIR"
  sha256sum "$DEB_NAME" > "$DEB_NAME.sha256"
)

echo "产物：$DEB_PATH"
echo "校验：$DEB_PATH.sha256"
