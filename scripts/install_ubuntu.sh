#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# shellcheck source=scripts/ubuntu_apt_helpers.sh
source "$ROOT/scripts/ubuntu_apt_helpers.sh"

if ! command -v python3 >/dev/null 2>&1; then
  echo "未找到 python3，将尝试自动安装 python3 和 python3-venv。" >&2
  corx_try_install_apt_packages python3 python3-venv || true
  hash -r
  if ! command -v python3 >/dev/null 2>&1; then
    echo "错误：仍未找到 python3。请手动执行：" >&2
    corx_print_manual_apt_commands python3 python3-venv
    exit 1
  fi
fi

python3 - <<'PY'
import sys
if sys.version_info < (3, 8):
    raise SystemExit("错误：需要 Python 3.8 或更高版本")
print("Python", sys.version.split()[0])
PY

# Ubuntu may ship Python without ensurepip until python3-venv is installed.
# Detect that exact condition before creating the project environment so an
# unrelated venv failure (permissions, disk space, etc.) never triggers apt.
if ! python3 -c 'import ensurepip' >/dev/null 2>&1; then
  echo "缺少 python3-venv，将尝试自动安装。" >&2
  corx_try_install_apt_packages python3-venv || true
fi

if ! python3 -m venv .venv; then
  echo >&2
  echo "无法创建虚拟环境。若上方自动安装失败，请手动执行：" >&2
  corx_print_manual_apt_commands python3-venv
  echo "然后重新运行：bash scripts/install_ubuntu.sh" >&2
  exit 1
fi
. .venv/bin/activate
rm -f .venv/.corx-install-ok

# Ubuntu 20.04 machines deployed in China often have a slow or unstable route
# to files.pythonhosted.org.  Keep every setting user-overridable, but provide
# resilient defaults and use the same configuration for PEP 517 dependencies
# and the large PySide6 wheel.
export PIP_INDEX_URL="${CORX_PIP_INDEX_URL:-${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}}"
export PIP_DEFAULT_TIMEOUT="${PIP_DEFAULT_TIMEOUT:-600}"
export PIP_RETRIES="${PIP_RETRIES:-10}"
export PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_PREFER_BINARY="${PIP_PREFER_BINARY:-1}"

echo "依赖下载源：$PIP_INDEX_URL"
echo "下载超时：${PIP_DEFAULT_TIMEOUT} 秒；失败重试：${PIP_RETRIES} 次"

if python -c 'import sys; raise SystemExit(0 if sys.version_info < (3, 9) else 1)'; then
  PIP_BOOTSTRAP=('pip<25.1' 'setuptools>=69,<76' 'wheel<0.46')
else
  PIP_BOOTSTRAP=('pip' 'setuptools>=69,<76' 'wheel<0.46')
fi

if ! python -m pip install --upgrade "${PIP_BOOTSTRAP[@]}"; then
  echo >&2
  echo "依赖下载失败。请检查网络后直接重新运行本脚本，无需删除 .venv。" >&2
  echo "若清华镜像不可用，可改用官方源：" >&2
  echo "  PIP_INDEX_URL=https://pypi.org/simple bash scripts/install_ubuntu.sh" >&2
  exit 1
fi

# Build requirements are already present in the venv.  Disabling build
# isolation prevents pip from creating another temporary environment and
# downloading setuptools/wheel for a second time.
if ! python -m pip install --no-build-isolation -e .; then
  echo >&2
  echo "项目依赖安装失败。可以直接重试，pip 会复用已经下载的缓存：" >&2
  echo "  bash scripts/install_ubuntu.sh" >&2
  echo "若当前镜像不可用，也可以切换官方源：" >&2
  echo "  PIP_INDEX_URL=https://pypi.org/simple bash scripts/install_ubuntu.sh" >&2
  exit 1
fi
if ! python - <<'PY'
import sys
import PySide6
import corx_relay_tool

print("依赖检查通过：Python", sys.version.split()[0], "+ PySide6", PySide6.__version__)
PY
then
  echo >&2
  echo "安装后的模块检查失败，完成标记尚未创建。请直接重新运行：" >&2
  echo "  bash scripts/install_ubuntu.sh" >&2
  exit 1
fi
touch .venv/.corx-install-ok

# System Qt libraries are managed by apt rather than pip.  Install mapped
# missing packages when possible, then enforce the same check before startup.
bash "$ROOT/scripts/check_ubuntu_gui.sh" --warn-only --auto-install

echo
echo "安装完成。运行：bash scripts/run_ubuntu.sh"
