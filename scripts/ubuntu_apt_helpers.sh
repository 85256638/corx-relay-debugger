#!/usr/bin/env bash

# Shared, deliberately small apt helper for the Ubuntu installer and launcher.
# This file is sourced by other scripts; it does not perform any action by itself.

corx_print_manual_apt_commands() {
  local packages=("$@")
  local command_prefix=""

  if (( EUID != 0 )); then
    if command -v sudo >/dev/null 2>&1; then
      command_prefix="sudo "
    else
      echo "请先切换到 root 用户，然后执行：" >&2
    fi
  fi

  echo "  ${command_prefix}apt-get update" >&2
  printf '  %sapt-get install -y --no-remove' "$command_prefix" >&2
  printf ' %s' "${packages[@]}" >&2
  printf '\n' >&2
}

corx_try_install_apt_packages() {
  local packages=("$@")
  local package
  local -a privilege=()
  local update_status=0

  if (( ${#packages[@]} == 0 )); then
    return 0
  fi

  # Callers only pass package names from hard-coded mappings.  Keep a second
  # validation boundary here so no option or shell fragment can reach apt-get.
  for package in "${packages[@]}"; do
    if [[ ! "$package" =~ ^[a-z0-9][a-z0-9+.-]*$ ]]; then
      echo "拒绝自动安装无效的软件包名称：$package" >&2
      return 2
    fi
  done

  case "${CORX_AUTO_INSTALL:-1}" in
    0|false|FALSE|no|NO|off|OFF)
      echo "已通过 CORX_AUTO_INSTALL=0 禁用自动安装。" >&2
      return 2
      ;;
  esac

  if ! command -v apt-get >/dev/null 2>&1; then
    echo "系统中没有 apt-get，无法自动安装 Ubuntu 软件包。" >&2
    return 2
  fi

  if (( EUID != 0 )); then
    if ! command -v sudo >/dev/null 2>&1; then
      echo "当前用户不是 root，且系统中没有 sudo，无法自动安装。" >&2
      return 2
    fi

    if [[ -t 0 || -t 2 ]]; then
      echo "需要管理员权限；sudo 可能会要求输入当前用户密码。" >&2
      if ! sudo -v; then
        echo "未能取得 sudo 权限，自动安装已取消。" >&2
        return 2
      fi
      privilege=(sudo)
    else
      # Never wait for a password when launched without an interactive terminal.
      # This still permits hosts configured with passwordless sudo for apt-get.
      privilege=(sudo -n)
    fi
  fi

  if [[ "${CORX_APT_INDEX_UPDATED:-0}" != "1" ]]; then
    echo >&2
    echo "正在刷新 Ubuntu 软件包索引……" >&2
    if "${privilege[@]}" apt-get update; then
      export CORX_APT_INDEX_UPDATED=1
    else
      update_status=$?
      echo "警告：apt-get update 失败（退出码：$update_status），继续尝试使用现有索引安装。" >&2
    fi
  else
    echo "Ubuntu 软件包索引已在本次安装中刷新，跳过重复更新。" >&2
  fi

  echo >&2
  echo "正在自动安装：${packages[*]}" >&2
  if "${privilege[@]}" env DEBIAN_FRONTEND=noninteractive \
      apt-get install -y --no-remove "${packages[@]}"; then
    if (( update_status != 0 )); then
      echo "软件包已使用现有索引安装完成。" >&2
    else
      echo "软件包自动安装完成。" >&2
    fi
    return 0
  else
    local install_status=$?
    echo "自动安装失败（apt-get 退出码：$install_status）。" >&2
    return "$install_status"
  fi
}
