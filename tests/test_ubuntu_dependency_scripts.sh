#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "$TMP_ROOT"' EXIT

passed=0

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

assert_contains() {
  local file="$1" expected="$2"
  grep -Fq -- "$expected" "$file" || fail "$(basename "$file") 缺少：$expected"
}

assert_not_contains() {
  local file="$1" unexpected="$2"
  if grep -Fq -- "$unexpected" "$file"; then
    fail "$(basename "$file") 不应包含：$unexpected"
  fi
}

new_fixture() {
  local name="$1"
  FIXTURE="$TMP_ROOT/$name/中文 项目"
  mkdir -p "$FIXTURE/scripts" "$FIXTURE/.venv/bin" "$FIXTURE/fake-bin" \
    "$FIXTURE/qt plugins/platforms"
  cp "$PROJECT_ROOT/scripts/check_ubuntu_gui.sh" "$FIXTURE/scripts/"
  cp "$PROJECT_ROOT/scripts/ubuntu_apt_helpers.sh" "$FIXTURE/scripts/"
  : > "$FIXTURE/qt plugins/platforms/libqxcb.so"
  : > "$FIXTURE/qt plugins/platforms/libqwayland-generic.so"
  : > "$FIXTURE/qt plugins/platforms/libqwayland-egl.so"
  : > "$FIXTURE/apt.log"
  : > "$FIXTURE/state"

  cat > "$FIXTURE/.venv/bin/python" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$FAKE_PLUGIN_DIR"
SH

  cat > "$FIXTURE/fake-bin/dpkg-query" <<'SH'
#!/usr/bin/env bash
if [[ "${FAKE_CURSOR_INSTALLED:-0}" == "1" || -s "$FAKE_STATE" ]]; then
  echo 'install ok installed'
  exit 0
fi
exit 1
SH

  cat > "$FIXTURE/fake-bin/ldd" <<'SH'
#!/usr/bin/env bash
if [[ "${FAKE_LDD_STATUS:-0}" != "0" ]]; then
  echo "fake ldd diagnostic failure" >&2
  exit "$FAKE_LDD_STATUS"
fi
case "${FAKE_LDD_SCENARIO:-known}" in
  clean)
    exit 0
    ;;
  unknown)
    echo 'libmystery-corx.so.9 => not found'
    ;;
  mixed)
    if [[ "${FAKE_KEEP_MISSING:-0}" == "1" || ! -s "$FAKE_STATE" ]]; then
      echo 'libxcb-cursor.so.0 => not found'
    fi
    echo 'libmystery-corx.so.9 => not found'
    ;;
  *)
    if [[ "${FAKE_KEEP_MISSING:-0}" != "1" && -s "$FAKE_STATE" ]]; then
      exit 0
    fi
    echo 'libxcb-cursor.so.0 => not found'
    echo 'libxcb-cursor.so.0 => not found'
    echo 'libxkbcommon-x11.so.0 => not found'
    ;;
esac
SH

  cat > "$FIXTURE/fake-bin/apt-get" <<'SH'
#!/usr/bin/env bash
printf 'apt-get' >> "$FAKE_APT_LOG"
printf ' %s' "$@" >> "$FAKE_APT_LOG"
printf '\n' >> "$FAKE_APT_LOG"
case "${1:-}" in
  update)
    exit "${FAKE_UPDATE_STATUS:-0}"
    ;;
  install)
    if [[ "${FAKE_INSTALL_STATUS:-0}" == "0" ]]; then
      echo installed > "$FAKE_STATE"
    fi
    exit "${FAKE_INSTALL_STATUS:-0}"
    ;;
esac
exit 0
SH

  cat > "$FIXTURE/fake-bin/sudo" <<'SH'
#!/usr/bin/env bash
printf 'sudo' >> "$FAKE_APT_LOG"
printf ' %s' "$@" >> "$FAKE_APT_LOG"
printf '\n' >> "$FAKE_APT_LOG"
[[ "${1:-}" == "-n" ]] && shift
[[ "${1:-}" == "-v" ]] && exit "${FAKE_SUDO_STATUS:-0}"
if [[ "${FAKE_SUDO_STATUS:-0}" != "0" ]]; then
  exit "$FAKE_SUDO_STATUS"
fi
exec "$@"
SH

  chmod +x "$FIXTURE/.venv/bin/python" "$FIXTURE/fake-bin/"*
  export FAKE_PLUGIN_DIR="$FIXTURE/qt plugins/platforms"
  export FAKE_APT_LOG="$FIXTURE/apt.log"
  export FAKE_STATE="$FIXTURE/state"
  export PATH="$FIXTURE/fake-bin:$ORIGINAL_PATH"
  unset CORX_APT_INSTALL_ATTEMPTED CORX_APT_INDEX_UPDATED CORX_AUTO_INSTALL
  unset FAKE_CURSOR_INSTALLED FAKE_KEEP_MISSING FAKE_LDD_SCENARIO
  unset FAKE_UPDATE_STATUS FAKE_INSTALL_STATUS FAKE_SUDO_STATUS FAKE_LDD_STATUS
}

run_check() {
  local expected_status="$1"
  shift
  local status=0
  QT_QPA_PLATFORM=xcb DISPLAY=:99 \
    bash "$FIXTURE/scripts/check_ubuntu_gui.sh" "$@" \
    > "$FIXTURE/output.log" 2>&1 || status=$?
  [[ "$status" == "$expected_status" ]] \
    || fail "期望退出码 $expected_status，实际 $status；输出：$(cat "$FIXTURE/output.log")"
}

test_auto_install_success() {
  new_fixture auto_success
  run_check 0 --auto-install
  assert_contains "$FIXTURE/apt.log" 'apt-get update'
  assert_contains "$FIXTURE/apt.log" 'apt-get install -y --no-remove libxcb-cursor0 libxkbcommon-x11-0'
  [[ "$(grep -c '^apt-get install' "$FIXTURE/apt.log")" == "1" ]] \
    || fail "相同软件包被重复安装"
  assert_contains "$FIXTURE/output.log" '软件包自动安装完成'
}

test_update_failure_uses_cached_index() {
  new_fixture update_failure
  export FAKE_UPDATE_STATUS=100
  run_check 0 --auto-install
  assert_contains "$FIXTURE/output.log" 'apt-get update 失败（退出码：100）'
  assert_contains "$FIXTURE/output.log" '软件包已使用现有索引安装完成'
}

test_install_failure_falls_back_once() {
  new_fixture install_failure
  local manual_prefix=""
  (( EUID != 0 )) && manual_prefix="sudo "
  export FAKE_INSTALL_STATUS=42
  run_check 1 --auto-install
  [[ "$(grep -c '^apt-get install' "$FIXTURE/apt.log")" == "1" ]] \
    || fail "自动安装失败后发生了循环重试"
  assert_contains "$FIXTURE/output.log" '自动安装失败（apt-get 退出码：42）'
  assert_contains "$FIXTURE/output.log" \
    "${manual_prefix}apt-get install -y --no-remove libxcb-cursor0 libxkbcommon-x11-0"
  assert_contains "$FIXTURE/output.log" '无需重建 .venv'
}

test_success_exit_but_recheck_missing() {
  new_fixture recheck_missing
  export FAKE_KEEP_MISSING=1
  run_check 1 --auto-install
  [[ "$(grep -c '^apt-get install' "$FIXTURE/apt.log")" == "1" ]] \
    || fail "复检仍缺包时发生了循环重试"
  assert_contains "$FIXTURE/output.log" '请手动执行'
}

test_opt_out_never_calls_apt() {
  new_fixture opt_out
  export CORX_AUTO_INSTALL=0
  run_check 1 --auto-install
  [[ ! -s "$FIXTURE/apt.log" ]] || fail "禁用自动安装后仍调用了 sudo/apt-get"
  assert_contains "$FIXTURE/output.log" '已通过 CORX_AUTO_INSTALL=0 禁用自动安装'
  assert_contains "$FIXTURE/output.log" '请手动执行'
}

test_unknown_library_is_never_installed() {
  new_fixture unknown
  export FAKE_CURSOR_INSTALLED=1
  export FAKE_LDD_SCENARIO=unknown
  run_check 1 --auto-install
  [[ ! -s "$FIXTURE/apt.log" ]] || fail "未知动态库被传给了自动安装器"
  assert_contains "$FIXTURE/output.log" 'libmystery-corx.so.9'
  assert_contains "$FIXTURE/output.log" 'QT_DEBUG_PLUGINS=1'
}

test_mixed_libraries_only_install_known_package() {
  new_fixture mixed
  export FAKE_LDD_SCENARIO=mixed
  run_check 1 --auto-install
  assert_contains "$FIXTURE/apt.log" 'apt-get install -y --no-remove libxcb-cursor0'
  assert_not_contains "$FIXTURE/apt.log" 'libmystery-corx.so.9'
  assert_contains "$FIXTURE/output.log" 'libmystery-corx.so.9'
  [[ "$(grep -c '^apt-get install' "$FIXTURE/apt.log")" == "1" ]] \
    || fail "已知包安装后对未知库发生了重复安装"
}

test_package_name_validation() {
  new_fixture invalid_package
  local status=0
  # shellcheck source=scripts/ubuntu_apt_helpers.sh
  source "$FIXTURE/scripts/ubuntu_apt_helpers.sh"
  corx_try_install_apt_packages '--dangerous-option' \
    > "$FIXTURE/output.log" 2>&1 || status=$?
  [[ "$status" == "2" ]] || fail "非法包名应返回 2"
  [[ ! -s "$FIXTURE/apt.log" ]] || fail "非法包名到达了 sudo/apt-get"
  assert_contains "$FIXTURE/output.log" '拒绝自动安装无效的软件包名称'
}

test_warn_only_and_clean_paths() {
  new_fixture warn_only
  export FAKE_INSTALL_STATUS=55
  run_check 0 --warn-only --auto-install
  assert_contains "$FIXTURE/output.log" '系统图形依赖尚未完整'

  new_fixture clean
  export FAKE_CURSOR_INSTALLED=1
  export FAKE_LDD_SCENARIO=clean
  run_check 0 --auto-install
  [[ ! -s "$FIXTURE/apt.log" ]] || fail "依赖齐全时仍调用了 apt-get"
}

test_no_display_and_invalid_flag() {
  new_fixture no_display
  local status=0
  env -u DISPLAY -u WAYLAND_DISPLAY -u QT_QPA_PLATFORM \
    bash "$FIXTURE/scripts/check_ubuntu_gui.sh" --auto-install \
    > "$FIXTURE/output.log" 2>&1 || status=$?
  [[ "$status" == "1" ]] || fail "无图形会话应返回 1"
  [[ ! -s "$FIXTURE/apt.log" ]] || fail "无图形会话时不应尝试 apt"

  status=0
  bash "$FIXTURE/scripts/check_ubuntu_gui.sh" --bad-option \
    > "$FIXTURE/output.log" 2>&1 || status=$?
  [[ "$status" == "2" ]] || fail "未知参数应返回 2"
}

test_ldd_failure_and_wayland_egl() {
  new_fixture ldd_failure
  export FAKE_CURSOR_INSTALLED=1
  export FAKE_LDD_STATUS=126
  run_check 1 --auto-install
  [[ ! -s "$FIXTURE/apt.log" ]] || fail "ldd 自身失败时不应猜测并安装软件包"
  assert_contains "$FIXTURE/output.log" 'ldd 无法完整检查 Qt 插件（退出码：126）'
  assert_contains "$FIXTURE/output.log" 'fake ldd diagnostic failure'

  new_fixture wayland_egl
  export FAKE_LDD_SCENARIO=clean
  local status=0
  QT_QPA_PLATFORM=wayland-egl WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/tmp \
    bash "$FIXTURE/scripts/check_ubuntu_gui.sh" --auto-install \
    > "$FIXTURE/output.log" 2>&1 || status=$?
  [[ "$status" == "0" ]] || fail "wayland-egl 正确插件检查应通过"
  [[ ! -s "$FIXTURE/apt.log" ]] || fail "Wayland 依赖齐全时仍调用 apt"
}

ORIGINAL_PATH="$PATH"
tests=(
  test_auto_install_success
  test_update_failure_uses_cached_index
  test_install_failure_falls_back_once
  test_success_exit_but_recheck_missing
  test_opt_out_never_calls_apt
  test_unknown_library_is_never_installed
  test_mixed_libraries_only_install_known_package
  test_package_name_validation
  test_warn_only_and_clean_paths
  test_no_display_and_invalid_flag
  test_ldd_failure_and_wayland_egl
)

for test_name in "${tests[@]}"; do
  "$test_name"
  passed=$((passed + 1))
  echo "PASS: $test_name"
done

echo "$passed 个 Ubuntu 依赖脚本测试全部通过。"
