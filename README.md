# 科星 CX-5104E-L 继电器调试工具

![Version](https://img.shields.io/badge/version-1.1.13-1769aa)
![Python](https://img.shields.io/badge/Python-3.8%2B-3776ab)
![Ubuntu](https://img.shields.io/badge/Ubuntu-20.04%20%7C%2022.04%20%7C%2024.04-e95420)
![Qt](https://img.shields.io/badge/GUI-PySide6-41cd52)

面向 Ubuntu 的中文桌面调试工具，目标设备为 **科星 CORX CX-5104E-L（4 路）**。支持科星私有 16 进制 TCP/UDP、Modbus TCP，以及原始 TCP/UDP 数据收发。

> [!WARNING]
> 这是非官方现场调试工具。连接真实负载前，请先在无负载或低风险测试回路验证 IP、端口、通道映射和继电器动作。

当前版本：**1.1.13**。普通现场机器推荐安装版本匹配的 Ubuntu 20.04 `amd64 .deb`；包内已经包含 Python、PySide6 和应用程序，APT 会按包元数据补齐 Qt/XCB/Wayland 系统库。本版本新增实机确认的 B0 `CH + AA` 兼容校验，修复 TCP 已连接但四路状态始终查询失败的问题。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/ui-preview-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/ui-preview.png">
  <img alt="连接本地模拟器后的主界面：通讯正常，继电器 1 和 3 开启，通信日志可见" src="docs/ui-preview.png">
</picture>

<details>
<summary>查看浅色与深色主题完整截图</summary>

#### 浅色主题

![浅色主界面：连接本地模拟器，通讯正常，继电器 1 和 3 开启](docs/ui-preview.png)

#### 深色主题

![深色主界面：连接本地模拟器，通讯正常，继电器 1 和 3 开启](docs/ui-preview-dark.png)

</details>

_两套主题使用相同的 1280×840 紧凑布局；截图均连接本地模拟器，不连接真实继电器或现场负载。_

## 项目定位

厂商 Windows 调试软件无法直接在 Ubuntu 现场机上运行，而普通网络调试工具又不了解继电器通道、查询帧和控制安全语义。本项目把连接管理、四路状态、顺序控制、通讯日志和协议诊断放进一个低资源占用的 PySide6 桌面界面，适合 RDP/VNC 远程操作和现场排障。

它不是 PLC/SCADA 平台，也不替代厂商对具体型号、固件和负载安全的确认。科星私有协议 profile 在完成目标固件实机抓包前保持 `provisional`（待验证）。

## 功能概览

| 分类 | 能力 |
| --- | --- |
| 连接 | 目标 IP/主机名、端口、TCP/UDP 会话、连接/断开、超时、有限重试、RTT |
| 科星协议 | A1 单路/全路开关、B0 四路状态查询、TCP/UDP、严格帧结构与地址校验 |
| Modbus TCP | `01` 读线圈、`05` 写单线圈、`0F` 写多线圈，Unit ID 和线圈起址可调 |
| 四路控制 | 单路开启/关闭/查询、查询全部、全部开启、紧急全部关闭 |
| 顺序控制 | 依次开启、依次关闭、开启后逆序关闭；顺序、间隔和循环次数可调 |
| 调试 | HEX/UTF-8 原始发送、TX/RX 字节统计、日志复制、CSV 导出 |
| 配置 | 多设备 profile、启动时加载上次选择、窗口与日志分区、顺序动作/容错和自动查询偏好恢复 |
| 主题 | 标题栏或“视图”菜单即时切换浅色/深色主题，并自动恢复上次选择 |
| 现场安全 | 普通写操作默认锁定、断线自动重新锁定、过期响应不更新状态 |
| 开发验证 | 本地有状态模拟器，Legacy TCP/UDP 与 Modbus TCP 共享继电器状态 |

补充说明：

- 输入目标 IP/主机名与端口，连接或断开设备。
- 内置三台可编辑的示例设备配置，保存后可在下次启动时自动加载上次选择的设备。
- 分别显示网络连接与继电器协议通讯状态，并显示最近响应时间和往返延迟（RTT）。
- 科星 16 进制协议：TCP、UDP；默认地址 `0x01`。
- Modbus TCP：功能码 `01`（读线圈）、`05`（写单线圈）、`0F`（写多线圈）。
- 4 路继电器分别开启、关闭和查询；查询全部、全部开启、紧急全部关闭。
- 顺序开启、顺序关闭、开启后逆序关闭；通道顺序、间隔、循环次数可调，可随时停止。
- 自动轮询；超时与有限重试；TX/RX 字节统计。
- HEX 或 UTF-8 原始发送、收发日志、复制和 CSV 导出。
- 连接后普通语义写操作默认锁定；必须手动勾选“允许控制”，断线后自动重新锁定。紧急全部关闭保持可用，以便在误开启时快速断开负载。
- 原始 TCP/UDP 页发送的是操作者输入的任意载荷，不受继电器语义控制锁保护；只应由了解目标协议的人员使用。
- 本地有状态模拟器，可在没有硬件时验证 TCP 拆包/粘包、顺序控制和 Modbus 流程。
- 内置 Noto Sans CJK SC 字体，英文 Ubuntu 上也能正确显示中文。
- 浅色/深色主题可在标题栏或“视图”菜单即时切换，选择会保存到 Qt 用户设置并在下次启动时恢复。
- 控制区与通信日志之间可拖动调整高度；默认优先保证日志可见，并记住窗口大小和分区比例。

## Ubuntu 安装与运行

主要目标和构建基线为 **Ubuntu 20.04 x86_64 / amd64**。`.deb` 在 Ubuntu 20.04 容器中构建，并在第二个干净 Ubuntu 20.04 容器完成安装和图形启动冒烟测试，避免从更新系统引入不兼容的 glibc。

### 推荐：安装 `.deb`

从 [GitHub Releases](https://github.com/85256638/corx-relay-debugger/releases) 下载同一版本的 `.deb` 和 `.deb.sha256`，在下载目录执行：

```bash
sha256sum -c corx-relay-debugger_1.1.13-1_amd64.deb.sha256
sudo apt install ./corx-relay-debugger_1.1.13-1_amd64.deb
```

安装后可从应用菜单打开“科星继电器调试工具”，也可以在终端运行：

```bash
corx-relay-debugger
```

升级时直接对新版 `.deb` 再执行 `sudo apt install ./文件名.deb`。卸载程序使用：

```bash
sudo apt remove corx-relay-debugger
```

升级或卸载软件包不会主动删除用户目录中的设备配置。配置仍保存在 `~/.config/corx-tools/corx-relay-debugger/`。

> [!NOTE]
> 应使用 `apt install ./文件.deb`，不要只运行 `dpkg -i`；APT 才会根据 `Depends` 自动安装缺少的图形运行库。当前正式 `.deb` 只发布 `amd64` 架构。

### 备用：源码脚本安装

Ubuntu 20.04 自带的 Python 3.8 可直接使用；脚本会选择兼容的 PySide6 6.6.3.1。代码和依赖脚本也设计为兼容 Ubuntu 22.04/24.04。

直接运行安装脚本即可：

```bash
cd corx-relay-debugger
bash scripts/install_ubuntu.sh
bash scripts/run_ubuntu.sh
```

若检测到缺少 `python3`、`python3-venv` 或已识别的 Qt/XCB/Wayland 系统库，脚本会列出软件包并尝试用 `apt-get` 自动安装。普通用户可能看到一次 `sudo` 密码提示；提权范围仅限软件包安装，调试工具仍以当前用户运行。自动安装失败、被取消、处于离线状态或当前用户没有管理员权限时，脚本会输出可直接复制的手动命令。

如需提前手动补齐全部常用图形运行库，可以执行：

```bash
sudo apt update
sudo apt install -y python3-venv libegl1 libgl1 libopengl0 libfontconfig1 \
  libdbus-1-3 libx11-6 libx11-xcb1 libxext6 libxfixes3 libxi6 \
  libxrender1 libxkbcommon0 libxkbcommon-x11-0 libxcb1 libxcb-cursor0 \
  libxcb-glx0 \
  libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
  libxcb-render-util0 libxcb-shape0 libxcb-shm0 libxcb-sync1 \
  libxcb-util1 libxcb-xfixes0 libxcb-xinerama0 libxcb-xkb1
```

安装程序默认使用清华 PyPI 镜像，并设置 600 秒读取超时和 10 次重试。若下载中途超时，**不需要删除 `.venv`**，直接再次运行即可复用 pip 缓存：

```bash
bash scripts/install_ubuntu.sh
```

如清华镜像在当前网络不可用，可以临时切换到官方源：

```bash
PIP_INDEX_URL=https://pypi.org/simple bash scripts/install_ubuntu.sh
```

也可以通过 `PIP_INDEX_URL`、`PIP_DEFAULT_TIMEOUT` 和 `PIP_RETRIES` 环境变量覆盖下载源、超时和重试次数。安装脚本会先把 `setuptools` 与 `wheel` 安装到项目虚拟环境，再以 `--no-build-isolation` 安装本项目，避免创建临时构建环境并重复下载依赖。

安装完成后以及每次启动前，`scripts/check_ubuntu_gui.sh` 会定位实际 Qt 平台插件，通过 `ldd` 检查缺失动态库，并只对内置映射表确认过的软件包尝试自动安装。安装后会重新检测；若仍有缺包，只显示剩余包的手动命令，从而避免 Qt 直接中止并产生核心转储。未识别的动态库不会被猜测或自动安装，而会提供 `QT_DEBUG_PLUGINS` 诊断命令。

如不希望脚本调用 `sudo` 或 `apt-get`，可以禁用自动安装：

```bash
CORX_AUTO_INSTALL=0 bash scripts/install_ubuntu.sh
CORX_AUTO_INSTALL=0 bash scripts/run_ubuntu.sh
```

无论自动安装是否成功，都不会执行整机 `apt upgrade`、自动移除软件包、`--fix-broken` 或修改用户的设备配置。系统依赖安装失败也无需删除或重建 `.venv`。

远程使用时，RDP/VNC 一般走 XCB；SSH 需要启用 X11 转发并确认 `echo "$DISPLAY"` 非空。不要用 `sudo bash scripts/run_ubuntu.sh` 启动图形程序，否则可能丢失 `DISPLAY`、`XAUTHORITY` 和用户配置。

首次启动会根据当前桌面的可用区域设置紧凑窗口并居中，默认最大为 `1280×840`。通信日志默认保留可查看多行记录的空间；可以拖动控制区与日志区之间的横向分隔条调整比例，关闭软件后会自动保存。若曾把分区调得不合适，可使用菜单“视图 → 恢复默认分区比例”。窗口被缩小时，控制区会提供滚动条，不再挤掉通信日志。

也可以手动安装：

```bash
python3 -m venv .venv
. .venv/bin/activate
export PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
export PIP_DEFAULT_TIMEOUT=600
export PIP_RETRIES=10
python -m pip install --upgrade 'pip<25.1' 'setuptools>=69,<76' 'wheel<0.46'
python -m pip install --no-build-isolation -e .
corx-relay-debugger
```

## 设备配置与启动加载

软件内置三台匿名化示例设备（默认均为科星 16 进制 TCP、端口 `50000`）：

| 设备配置 | IP 地址 |
| --- | --- |
| 示例继电器 1 | `192.0.2.10` |
| 示例继电器 2 | `192.0.2.20` |
| 示例继电器 3 | `192.0.2.30` |

> [!IMPORTANT]
> `192.0.2.0/24` 是 RFC 5737 保留的文档示例网段，不能用于连接真实设备。首次使用时，请逐个选择示例继电器，填写实际设备的 IP、端口和协议参数，并点击“保存”。

在“设备”下拉框选择设备后，可以修改 IP、端口、协议模式、超时、重试以及 Modbus 参数；点击“保存”即可写入该设备配置。软件也会在切换设备、连接设备和正常退出时保存当前配置。

Ubuntu 上的设备配置文件位于：

```text
~/.config/corx-tools/corx-relay-debugger/device_profiles.json
```

若设置了 `XDG_CONFIG_HOME`，文件会保存到 `$XDG_CONFIG_HOME/corx-tools/corx-relay-debugger/device_profiles.json`。启动时会自动加载三台设备的已保存参数，并恢复上次选择的设备；**出于现场控制安全考虑，软件不会在启动时自动连接继电器**，仍需手动点击“连接”。如果配置文件损坏或内容无效，软件会安全地恢复内置默认配置并给出提示。

Qt 用户设置会保存浅色/深色主题、窗口大小、日志分区位置、协议模式、顺序动作、通道顺序、步骤间隔、循环次数、单步失败后继续、自动查询开关和轮询间隔。损坏、类型错误或越界的设置值会回退到安全默认值。控制解锁、未完成序列和当前连接不会保存；每次启动仍由操作者主动连接并重新确认控制权限。

## 如何判断连接和通讯是否成功

“连接成功”和“继电器通讯正常”是两个不同层级：

| 界面信号 | 含义 | 是否证明继电器通讯正常 |
| --- | --- | --- |
| 按钮变为“断开” | TCP 套接字已连接；UDP 模式表示本地会话已就绪 | 否，只证明网络会话已建立 |
| 黄色“已连接 · 验证中” | 正在等待连接后的首次自动查询 | 否 |
| 绿色“通讯正常” | 已收到并正确解析符合当前请求的科星或 Modbus 响应 | 是 |
| 蓝色“兼容校验” | B0 帧首校验字节 CH 正确，但现场固件使用固定 `AA` 尾字节；帧结构、地址和四路状态范围均已验证 | 是，使用实机兼容校验 |
| 蓝色“通讯已建立 · 固件无校验” | B0 帧结构、地址和状态范围有效，但固件按文档允许的方式返回 `00 00`、未提供校验 | 已确认协议响应；状态未经校验 |
| 黄色“设备有响应/需核对” | 收到有效拒绝、主动上传或其他需人工核对的响应 | 设备可达，但本次操作不算成功 |
| 红色“通讯异常” | 超时、无法解析、错误校验或请求失败 | 否 |
| 蓝色“对端有响应” | 原始模式收到任意对端数据 | 不能确认对端就是继电器 |

顶部详情同时显示最近响应时间和 RTT。若按钮已经是“断开”但状态为红色，应先核对协议模式、端口、设备地址和供电，而不是把 TCP 建连误认为控制通讯成功。

## 先用模拟器验证

终端 1：

```bash
. .venv/bin/activate
corx-relay-simulator
```

终端 2：启动 GUI，选择：

- 科星 16 进制 TCP：`127.0.0.1:50000`
- 科星 16 进制 UDP：`127.0.0.1:50000`
- Modbus TCP：`127.0.0.1:1502`

模拟器的 Legacy 与 Modbus 端点共享同一组继电器状态，因此可以用一种协议写、另一种协议查询。

## 已知边界

- 一次只连接和操作一个设备；三台示例 profile 用于快速切换，不是同时监控面板。
- 没有自动发现、自动重连、MQTT、开关量输入监视或长期历史数据库。
- Legacy TCP/UDP 和 Modbus TCP 本身没有加密和应用层身份认证，只应部署在隔离局域网或可信 VPN 中。
- “紧急全部关闭”是软件网络命令，不是硬接线急停，不能替代现场安全联锁。

## 连接真实设备

仓库中的三台地址仅用于文档示例，不能连接真实继电器。首次连接前必须在对应设备配置中填写并保存真实 IP、端口和协议参数；科星 TCP/UDP 常用端口为 `50000`，切换为 Modbus TCP 时应确认设备实际端口（标准端口通常为 `502`）。

首次实机验证建议：

1. 断开危险负载，只保留指示灯或低风险测试回路。
2. 先连接并执行“查询全部”，确认查询不会改变状态。
3. 解锁控制，逐路测试 1–4：开启、查询、关闭、再查询。
4. 验证顺序控制和“停止”，最后验证紧急全关。
5. 分别测试需要使用的 TCP、UDP 或 Modbus TCP 模式，并保存通信日志。

## 协议可靠性说明

用户提供的 Word 文件名明确标注“（不推荐）”。其中 A1 明确开关控制与 B0 状态查询的格式自洽，并与 Windows 配套软件中的精确命令一致。文档明确写明网络设备的 B0 校验“可以不计算”；实机抓包进一步确认部分 CX-5104E-L 固件返回“正确 CH + 固定 `AA` 尾字节”。本工具只接受完整 CH/CL、精确 `00 00` 或实机确认的“正确 CH + `AA`”三种模式；其他非零错误校验、错误地址和超出四路的状态位仍会拒绝。33/35/44 高级动作依赖厂商软件预设时间，且文档示例存在复制错误，因此本工具没有用它们实现默认顺序控制，而是按间隔逐路发送 A1 明确状态帧。

Word 仅宣称支持 Modbus TCP，没有提供线圈表。这里的线圈地址 `0..7`、Unit ID `1` 和功能码向量来自用户提供的 Windows 软件静态分析，界面允许修改线圈起址和 Unit ID。详细证据与命令表见 [协议说明](docs/protocol-notes.md)。

在完成目标型号和固件的实机抓包前，设备 profile 保持 `provisional`（待验证）状态。

## 测试

核心测试不依赖 Qt：

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

安装 PySide6 后，测试套件还会自动执行 GUI + 模拟设备端到端测试。覆盖内容包括：黄金命令向量、校验、Modbus MBAP、异常响应、TCP 拆包/粘包、Legacy/Modbus 共享状态、设备配置保存与恢复、损坏 Qt 设置安全回退、连接/通讯状态、GUI 查询/控制/序列/紧急全关、浅深主题即时切换与持久化，以及窗口缩放、日志可见行数与分区位置恢复。

发布前使用的完整命令：

```bash
python -m pytest -q
bash tests/test_ubuntu_dependency_scripts.sh
bash tests/test_deb_packaging.sh
```

GitHub Actions 会在 Python 3.8 和 3.11 上执行协议、GUI、配置与版本一致性测试，并静态验证 Debian 包结构。正式版本还会在干净 Ubuntu 20.04 容器安装 `.deb`，检查动态库并启动一次离屏 GUI。

## 项目结构

```text
src/corx_relay_tool/   应用、协议、传输、配置与 UI
scripts/               Ubuntu 安装、启动和依赖检查脚本
tests/                 协议、模拟器、GUI 与 Ubuntu 脚本测试
tools/                 模拟器入口和 README 截图工具
packaging/             桌面入口与 PyInstaller 配置
docs/                  协议依据和界面截图
```

## 构建 `.deb` 与便携包

必须在最老的目标 Ubuntu 上构建 Linux 包，不能在 Windows 上可靠地产出 Linux 可执行文件：

```bash
bash scripts/build_deb.sh
```

`build_deb.sh` 会先构建一次 PyInstaller onedir，随后同时生成版本化便携包和 `.deb`，不会重复编译。只需要便携包时可单独运行 `bash scripts/build_linux_portable.sh`。

主要产物为：

```text
dist/corx-relay-debugger_1.1.13-1_amd64.deb
dist/CORX-Relay-Debugger-linux-x86_64-v1.1.13.tar.gz
```

两者都使用 PyInstaller onedir 运行时，目标机无需安装 Python。`.deb` 额外提供 APT 依赖解析、应用菜单、版本化升级和标准卸载。完整发布流程见 [RELEASING.md](RELEASING.md)。

## 第三方资产

- 运行时：CPython；`.deb` 随包保留 Ubuntu 提供的完整版权与许可文本。
- GUI：PySide6 Essentials（LGPL）。
- 打包：PyInstaller（GPLv2-or-later + Bootloader Exception）。
- 中文字体：Noto Sans CJK SC，许可证见 `src/corx_relay_tool/assets/fonts/OFL-Noto-CJK.txt`。
- 参考项目 [iamcc30/tcp-debug-tool](https://github.com/iamcc30/tcp-debug-tool)：本项目只参考通用 TCP 调试工具的产品思路，没有复制其代码。

本项目是非官方调试工具，不代表科星互联对目标设备、固件或现场负载作出安全保证。

第三方组件和字体许可证见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)，安全边界和问题报告方式见 [SECURITY.md](SECURITY.md)。

## 项目许可证

当前仓库尚未声明项目级开源许可证。公开可见不等于授权复制、修改或再发布；第三方组件仍分别遵循其原有许可证。项目所有者确认许可证后，本节和 `pyproject.toml` 会同步更新。
