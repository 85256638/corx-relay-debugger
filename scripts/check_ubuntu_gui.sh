#!/usr/bin/env bash
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv"
WARN_ONLY=0
AUTO_INSTALL=0

while (( $# > 0 )); do
  case "$1" in
    --warn-only) WARN_ONLY=1 ;;
    --auto-install) AUTO_INSTALL=1 ;;
    *)
      echo "用法：bash scripts/check_ubuntu_gui.sh [--warn-only] [--auto-install]" >&2
      exit 2
      ;;
  esac
  shift
done

fail_or_warn() {
  if (( WARN_ONLY )); then
    echo "系统图形依赖尚未完整；Python 环境已经安装，可以补齐系统包后再运行。" >&2
    return 0
  fi
  return 1
}

raw_platform="${QT_QPA_PLATFORM:-}"
if [[ -n "$raw_platform" ]]; then
  # Qt accepts values such as "wayland;xcb" and "xcb:option=value".
  platform="${raw_platform%%;*}"
  platform="${platform%%:*}"
elif [[ "${XDG_SESSION_TYPE:-}" == "wayland" && -n "${WAYLAND_DISPLAY:-}" ]]; then
  platform="wayland"
elif [[ -n "${DISPLAY:-}" ]]; then
  platform="xcb"
elif [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
  platform="wayland"
elif (( WARN_ONLY )); then
  # Installation over SSH/headless is valid. Check the XCB libraries most
  # Ubuntu remote-desktop sessions will need, but do not fail installation.
  platform="xcb"
else
  echo "未检测到图形桌面会话（DISPLAY/WAYLAND_DISPLAY 均为空）。" >&2
  echo "请在 Ubuntu 桌面、RDP/VNC 会话中运行；SSH 请启用 X11 转发。" >&2
  exit 1
fi

case "$platform" in
  offscreen|minimal|minimalegl|linuxfb|vnc|eglfs|vkkhrdisplay)
    exit 0
    ;;
  xcb)
    if [[ -z "${DISPLAY:-}" && $WARN_ONLY -eq 0 ]]; then
      echo "Qt 平台已指定为 xcb，但 DISPLAY 为空，无法打开窗口。" >&2
      echo "请在图形桌面/RDP/VNC 会话运行，或为 SSH 启用 X11 转发。" >&2
      exit 1
    fi
    plugin_name="libqxcb.so"
    platform_label="XCB"
    ;;
  wayland|wayland-egl)
    if [[ $WARN_ONLY -eq 0 && ( -z "${WAYLAND_DISPLAY:-}" || -z "${XDG_RUNTIME_DIR:-}" ) ]]; then
      echo "Qt 平台已指定为 Wayland，但 WAYLAND_DISPLAY 或 XDG_RUNTIME_DIR 为空。" >&2
      echo "请在有效的 Wayland 桌面会话中运行，或改用可用的 X11/RDP/VNC 会话。" >&2
      exit 1
    fi
    if [[ "$platform" == "wayland-egl" ]]; then
      plugin_name="libqwayland-egl.so"
    else
      plugin_name="libqwayland-generic.so"
    fi
    platform_label="Wayland"
    ;;
  *)
    # Let Qt handle uncommon explicitly requested backends.
    exit 0
    ;;
esac

plugin_dir="$("$VENV/bin/python" - <<'PY' 2>/dev/null || true
from pathlib import Path
import PySide6

print(Path(PySide6.__file__).resolve().parent / "Qt" / "plugins" / "platforms")
PY
)"
plugin="$plugin_dir/$plugin_name"
if [[ "$platform" == "wayland" && ! -f "$plugin" ]]; then
  plugin="$plugin_dir/libqwayland-egl.so"
fi

if [[ -z "$plugin_dir" || ! -f "$plugin" ]]; then
  echo "找不到 Qt ${platform_label} 平台插件：$plugin" >&2
  echo "请重新运行：bash scripts/install_ubuntu.sh" >&2
  fail_or_warn
  exit $?
fi

missing_packages=()
unknown_sonames=()
ldd_failed=0
ldd_status=0
ldd_output=""

add_package() {
  local candidate="$1" existing
  for existing in "${missing_packages[@]}"; do
    [[ "$existing" == "$candidate" ]] && return
  done
  missing_packages+=("$candidate")
}

add_unknown() {
  local candidate="$1" existing
  for existing in "${unknown_sonames[@]}"; do
    [[ "$existing" == "$candidate" ]] && return
  done
  unknown_sonames+=("$candidate")
}

package_for_soname() {
  case "$1" in
    libxcb-cursor.so.0) echo libxcb-cursor0 ;;
    libxkbcommon-x11.so.0) echo libxkbcommon-x11-0 ;;
    libX11-xcb.so.1) echo libx11-xcb1 ;;
    libxcb-icccm.so.4) echo libxcb-icccm4 ;;
    libxcb-image.so.0) echo libxcb-image0 ;;
    libxcb-keysyms.so.1) echo libxcb-keysyms1 ;;
    libxcb-render-util.so.0) echo libxcb-render-util0 ;;
    libxcb-xinerama.so.0) echo libxcb-xinerama0 ;;
    libxcb-xkb.so.1) echo libxcb-xkb1 ;;
    libxcb-util.so.1) echo libxcb-util1 ;;
    libxcb-randr.so.0) echo libxcb-randr0 ;;
    libxcb-shape.so.0) echo libxcb-shape0 ;;
    libxcb-shm.so.0) echo libxcb-shm0 ;;
    libxcb-sync.so.1) echo libxcb-sync1 ;;
    libxcb-xfixes.so.0) echo libxcb-xfixes0 ;;
    libwayland-client.so.0) echo libwayland-client0 ;;
    libwayland-cursor.so.0) echo libwayland-cursor0 ;;
    libwayland-egl.so.1) echo libwayland-egl1 ;;
    libEGL.so.1) echo libegl1 ;;
    libGL.so.1) echo libgl1 ;;
    libfontconfig.so.1) echo libfontconfig1 ;;
    libdbus-1.so.3) echo libdbus-1-3 ;;
    *) return 1 ;;
  esac
}

# Qt 6.5+ requires xcb-cursor for the XCB backend, but some builds load it
# dynamically so it is not guaranteed to appear in ldd output.
if [[ "$platform" == "xcb" ]] && command -v dpkg-query >/dev/null 2>&1; then
  if ! dpkg-query -W -f='${Status}' libxcb-cursor0 2>/dev/null \
      | grep -q '^install ok installed$'; then
    add_package libxcb-cursor0
  fi
fi

if command -v ldd >/dev/null 2>&1; then
  if ldd_output="$(LC_ALL=C ldd "$plugin" 2>&1)"; then
    ldd_status=0
  else
    ldd_status=$?
    ldd_failed=1
  fi
  while IFS= read -r soname; do
    [[ -z "$soname" ]] && continue
    if package="$(package_for_soname "$soname")"; then
      add_package "$package"
    else
      add_unknown "$soname"
    fi
  done < <(printf '%s\n' "$ldd_output" | awk '/=> not found/{print $1}')
else
  ldd_failed=1
  ldd_status=127
  ldd_output="系统中找不到 ldd 命令"
fi

if (( ${#missing_packages[@]} == 0 && ${#unknown_sonames[@]} == 0 && ldd_failed == 0 )); then
  exit 0
fi

echo "Qt ${platform_label} 平台插件无法启动，缺少 Ubuntu 系统依赖。" >&2
if (( ${#missing_packages[@]} > 0 )); then
  echo >&2
  echo "缺少的软件包：${missing_packages[*]}" >&2

  if (( AUTO_INSTALL )) && [[ "${CORX_APT_INSTALL_ATTEMPTED:-0}" != "1" ]]; then
    # Only package names produced by package_for_soname/add_package reach this
    # helper.  Unknown libraries are deliberately never guessed or installed.
    # shellcheck source=scripts/ubuntu_apt_helpers.sh
    source "$ROOT/scripts/ubuntu_apt_helpers.sh"
    echo "将尝试自动安装以上软件包；不会升级系统或以 root 身份启动本软件。" >&2
    corx_try_install_apt_packages "${missing_packages[@]}" || true

    # Always perform a full fresh check.  This handles partial apt success and
    # ensures the fallback command lists only packages that are still missing.
    export CORX_APT_INSTALL_ATTEMPTED=1
    recheck_args=()
    (( WARN_ONLY )) && recheck_args+=(--warn-only)
    exec bash "$0" "${recheck_args[@]}"
  fi

  echo "请手动执行：" >&2
  # shellcheck source=scripts/ubuntu_apt_helpers.sh
  source "$ROOT/scripts/ubuntu_apt_helpers.sh"
  corx_print_manual_apt_commands "${missing_packages[@]}"
fi
if (( ${#unknown_sonames[@]} > 0 )); then
  echo >&2
  echo "另外缺少未映射的动态库：${unknown_sonames[*]}" >&2
  echo "安装已知软件包后若仍失败，可诊断：" >&2
  echo "  QT_DEBUG_PLUGINS=1 bash scripts/run_ubuntu.sh" >&2
fi
if (( ldd_failed )); then
  echo >&2
  echo "ldd 无法完整检查 Qt 插件（退出码：$ldd_status）：" >&2
  if [[ -n "$ldd_output" ]]; then
    printf '%s\n' "$ldd_output" | sed 's/^/  /' >&2
  fi
  echo "请确认系统架构与安装包匹配，然后运行：" >&2
  echo "  QT_DEBUG_PLUGINS=1 bash scripts/run_ubuntu.sh" >&2
fi
echo >&2
echo "补齐后重新运行：bash scripts/run_ubuntu.sh（无需重建 .venv）" >&2

fail_or_warn
exit $?
