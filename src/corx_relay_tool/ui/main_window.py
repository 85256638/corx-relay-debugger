from __future__ import annotations

import csv
import itertools
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..services.device_profiles import DeviceProfile, DeviceProfileStore
from ..services.protocol_facade import DeviceRejectedError, ProtocolError, ProtocolFacade
from ..services.settings import AppSettings, SettingsStore
from ..transport.session_worker import SessionWorker
from ..version import __version__
from .theme import (
    DARK_THEME,
    LIGHT_THEME,
    apply_application_theme,
    normalize_theme,
    refresh_widget_style,
)
from .widgets import RelayCard, TrafficLog


MODE_LABELS = {
    "legacy_tcp": "科星 TCP",
    "legacy_udp": "科星 UDP",
    "modbus_tcp": "Modbus TCP",
    "raw_tcp": "原始 TCP",
    "raw_udp": "原始 UDP",
}
CONTROL_MODES = {"legacy_tcp", "legacy_udp", "modbus_tcp"}
DEFAULT_PORTS = {"modbus_tcp": 502, "legacy_tcp": 50000, "legacy_udp": 50000,
                 "raw_tcp": 50000, "raw_udp": 50000}


class MainWindow(QMainWindow):
    session_open_requested = Signal(object)
    session_close_requested = Signal()
    request_execute_requested = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("科星 CX-5104E-L 继电器调试工具")
        self.setMinimumSize(1080, 700)

        self._store = SettingsStore()
        self._settings = self._store.load()
        self._theme_name = normalize_theme(self._settings.theme)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_application_theme(app, self._theme_name)
        self._profile_store = DeviceProfileStore()
        self._profile_store.load()
        self._active_profile_id: str | None = None
        self._profile_applying = False
        self._protocol = ProtocolFacade(channel_count=4)
        self._request_ids = itertools.count(1)
        self._transaction_id = 0
        self._connected = False
        self._communication_verified = False
        self._last_response_at = ""
        self._last_rtt_ms: float | None = None
        self._logged_protocol_messages: set[str] = set()
        self._busy = False
        self._current_request: dict[str, Any] | None = None
        self._tx_bytes = 0
        self._rx_bytes = 0
        self._restoring = True
        self._last_mode = self._settings.mode
        self._emergency_pending = False

        self._sequence_running = False
        self._sequence_steps: list[tuple[int, bool]] = []
        self._sequence_index = 0

        self._build_ui()
        self._sync_theme_controls()
        self.traffic_log.set_theme(self._theme_name)
        self._build_worker()
        self._build_timers()
        self._restore_settings()
        self._restore_ui_state()
        self._restoring = False
        self._on_mode_changed()
        self._update_permissions()

        self.traffic_log.append_note(
            "协议依据尚待目标固件实机确认；首次使用请在无负载测试台验证。",
            "INFO",
        )

    # ---- UI construction -------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(12, 5, 12, 5)
        outer.setSpacing(4)
        outer.addWidget(self._build_compact_header())
        outer.addWidget(self._build_connection_panel())

        self.main_splitter = QSplitter(Qt.Orientation.Vertical)
        self.main_splitter.setObjectName("mainWorkspaceSplitter")
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setHandleWidth(6)
        self.control_panel = QWidget()
        control_policy = self.control_panel.sizePolicy()
        control_policy.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        self.control_panel.setSizePolicy(control_policy)
        upper_layout = QHBoxLayout(self.control_panel)
        upper_layout.setContentsMargins(0, 0, 0, 0)
        upper_layout.setSpacing(10)
        upper_layout.addWidget(self._build_relay_panel(), 3)
        upper_layout.addWidget(self._build_sequence_panel(), 2)
        self.control_panel.setMinimumHeight(self.control_panel.minimumSizeHint().height())
        self.control_scroll = QScrollArea()
        self.control_scroll.setObjectName("controlScroll")
        self.control_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.control_scroll.setWidgetResizable(True)
        self.control_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.control_scroll.setWidget(self.control_panel)
        self.main_splitter.addWidget(self.control_scroll)
        self.main_splitter.addWidget(self._build_console_tabs())
        self.main_splitter.setCollapsible(0, False)
        self.main_splitter.setCollapsible(1, False)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([290, 230])
        self.main_splitter.handle(1).setToolTip("拖动以调整控制区和日志区高度")
        outer.addWidget(self.main_splitter, 1)

        self.setCentralWidget(root)
        self._build_status_bar()
        self._build_menu()

    def _build_compact_header(self) -> QFrame:
        widget = QFrame()
        widget.setObjectName("compactHeader")
        widget.setMinimumHeight(34)
        widget.setMaximumHeight(38)
        self.compact_header = widget
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(8)

        title = QLabel("CX-5104E-L 调试工具")
        title.setObjectName("appTitle")
        font = QFont()
        font.setPointSize(13)
        font.setWeight(QFont.Weight.DemiBold)
        title.setFont(font)
        subtitle = QLabel("4 路继电器 · TCP/UDP/Modbus TCP")
        subtitle.setObjectName("mutedText")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        self.safety_note = QLabel(
            "控制默认锁定 · 查询/紧急全关可用 · 操作前确认设备、通道和负载"
        )
        self.safety_note.setObjectName("safetyNote")
        self.safety_note.setToolTip(
            "连接后普通控制默认锁定；查询和紧急全部关闭仍可用。"
            "确认设备、通道和负载安全后，再启用“允许控制”。"
        )
        self.safety_note.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        layout.addWidget(self.safety_note, 1)

        self.theme_toggle_button = QPushButton()
        self.theme_toggle_button.setObjectName("themeToggle")
        self.theme_toggle_button.setMinimumWidth(68)
        self.theme_toggle_button.clicked.connect(self._toggle_theme)
        layout.addWidget(self.theme_toggle_button)

        self.connection_badge = QLabel("● 未连接")
        self.connection_badge.setObjectName("connectionBadge")
        self.connection_badge.setProperty("commState", "disconnected")
        layout.addWidget(self.connection_badge)
        return widget

    def _build_connection_panel(self) -> QGroupBox:
        box = QGroupBox("连接")
        root = QVBoxLayout(box)
        root.setContentsMargins(8, 6, 8, 7)
        root.setSpacing(5)
        primary_row = QHBoxLayout()
        primary_row.setSpacing(7)
        secondary_row = QHBoxLayout()
        secondary_row.setSpacing(7)

        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(150)
        self.profile_combo.setMaximumWidth(210)
        self.profile_combo.setToolTip("选择设备后会自动加载其 IP、端口和协议参数")
        self.save_profile_button = QPushButton("保存")
        self.save_profile_button.setMinimumWidth(58)
        self.save_profile_button.setToolTip("保存当前设备的 IP、端口和通讯参数")
        self.profile_file_label = QLabel("启动时自动加载上次使用的设备配置", box)
        self.profile_file_label.hide()
        self.profile_file_label.setToolTip(str(self._profile_store.path))
        primary_row.addWidget(QLabel("设备"))
        primary_row.addWidget(self.profile_combo)
        primary_row.addWidget(self.save_profile_button)

        self.mode_combo = QComboBox()
        for mode, label in MODE_LABELS.items():
            self.mode_combo.addItem(label, mode)
        self.mode_combo.setMinimumWidth(140)
        self.mode_combo.setMaximumWidth(180)
        primary_row.addWidget(QLabel("协议"))
        primary_row.addWidget(self.mode_combo)

        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("例如 192.0.2.10")
        self.host_edit.setClearButtonEnabled(True)
        self.host_edit.setMinimumWidth(150)
        self.host_edit.setMaximumWidth(280)
        primary_row.addWidget(QLabel("IP / 主机"))
        primary_row.addWidget(self.host_edit, 1)

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setMinimumWidth(80)
        self.port_spin.setMaximumWidth(90)
        primary_row.addWidget(QLabel("端口"))
        primary_row.addWidget(self.port_spin)

        self.connect_button = QPushButton("连接")
        self.connect_button.setProperty("role", "primary")
        self.connect_button.setMinimumWidth(76)
        primary_row.addWidget(self.connect_button)

        self.unlock_check = QCheckBox("允许控制")
        self.unlock_check.setToolTip("断开或重连后会自动重新锁定")
        primary_row.addWidget(self.unlock_check)

        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(100, 10000)
        self.timeout_spin.setSuffix(" ms")
        self.timeout_spin.setSingleStep(100)
        self.timeout_spin.setMaximumWidth(130)
        self.retry_spin = QSpinBox()
        self.retry_spin.setRange(0, 3)
        self.retry_spin.setMaximumWidth(80)
        self.retry_spin.setToolTip("仅对查询和明确的开/关状态命令重试")
        self.unit_id_spin = QSpinBox()
        self.unit_id_spin.setRange(0, 255)
        self.unit_id_spin.setMaximumWidth(80)
        self.coil_base_spin = QSpinBox()
        self.coil_base_spin.setRange(0, 65531)
        self.coil_base_spin.setMaximumWidth(110)
        self.coil_base_spin.setToolTip("Modbus 单路控制的第一路线圈地址；默认 0")

        self.communication_detail = QLabel("通讯状态：未连接")
        self.communication_detail.setObjectName("communicationDetail")
        self.communication_detail.setProperty("commState", "disconnected")
        self.communication_detail.setMinimumWidth(210)
        self.communication_detail.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        secondary_row.addWidget(self.communication_detail, 1)

        self.timeout_label = QLabel("超时")
        self.retry_label = QLabel("重试")
        self.unit_id_label = QLabel("Unit ID")
        self.coil_base_label = QLabel("线圈起址")
        secondary_row.addWidget(self.timeout_label)
        secondary_row.addWidget(self.timeout_spin)
        secondary_row.addWidget(self.retry_label)
        secondary_row.addWidget(self.retry_spin)
        secondary_row.addWidget(self.unit_id_label)
        secondary_row.addWidget(self.unit_id_spin)
        secondary_row.addWidget(self.coil_base_label)
        secondary_row.addWidget(self.coil_base_spin)

        self.auto_poll_check = QCheckBox("自动查询")
        self.poll_interval_spin = QSpinBox()
        self.poll_interval_spin.setRange(500, 60000)
        self.poll_interval_spin.setSingleStep(500)
        self.poll_interval_spin.setSuffix(" ms")
        self.poll_interval_spin.setMaximumWidth(120)
        secondary_row.addWidget(self.auto_poll_check)
        secondary_row.addWidget(self.poll_interval_spin)
        root.addLayout(primary_row)
        root.addLayout(secondary_row)

        self.connect_button.clicked.connect(self._toggle_connection)
        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        self.save_profile_button.clicked.connect(self._save_active_profile)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.unlock_check.toggled.connect(self._on_unlock_changed)
        self.auto_poll_check.toggled.connect(self._update_poll_timer)
        self.poll_interval_spin.valueChanged.connect(self._update_poll_timer)
        return box

    def _build_relay_panel(self) -> QGroupBox:
        box = QGroupBox("继电器状态与控制")
        relay_policy = box.sizePolicy()
        relay_policy.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        box.setSizePolicy(relay_policy)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.relay_cards: dict[int, RelayCard] = {}
        for index, channel in enumerate(range(1, 5)):
            card = RelayCard(channel)
            card.open_requested.connect(lambda ch: self._set_channel(ch, True))
            card.close_requested.connect(lambda ch: self._set_channel(ch, False))
            card.query_requested.connect(self._query_channel)
            self.relay_cards[channel] = card
            grid.addWidget(card, index // 2, index % 2)
        layout.addLayout(grid)

        actions = QHBoxLayout()
        self.query_all_button = QPushButton("查询全部")
        self.all_on_button = QPushButton("全部开启")
        self.emergency_off_button = QPushButton("紧急全部关闭")
        self.emergency_off_button.setProperty("role", "danger")
        self.query_all_button.clicked.connect(lambda: self._query_all("manual"))
        self.all_on_button.clicked.connect(self._confirm_all_on)
        self.emergency_off_button.clicked.connect(self._emergency_all_off)
        actions.addWidget(self.query_all_button)
        actions.addWidget(self.all_on_button)
        actions.addStretch(1)
        actions.addWidget(self.emergency_off_button)
        layout.addLayout(actions)
        return box

    def _build_sequence_panel(self) -> QGroupBox:
        box = QGroupBox("顺序控制")
        sequence_policy = box.sizePolicy()
        sequence_policy.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        box.setSizePolicy(sequence_policy)
        root = QVBoxLayout(box)
        root.setContentsMargins(10, 10, 10, 9)
        root.setSpacing(5)
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(6)

        self.sequence_action_combo = QComboBox()
        self.sequence_action_combo.addItem("依次开启", "open")
        self.sequence_action_combo.addItem("依次关闭", "close")
        self.sequence_action_combo.addItem("开启后逆序关闭", "cycle")
        self.sequence_order_edit = QLineEdit()
        self.sequence_order_edit.setPlaceholderText("1,2,3,4")
        self.sequence_order_edit.setToolTip("可输入 1,2,3,4 或 4→3→2→1，也可只选部分通道")
        self.sequence_interval_spin = QSpinBox()
        self.sequence_interval_spin.setRange(50, 60000)
        self.sequence_interval_spin.setSingleStep(50)
        self.sequence_interval_spin.setSuffix(" ms")
        self.sequence_repeat_spin = QSpinBox()
        self.sequence_repeat_spin.setRange(1, 999)
        self.sequence_repeat_spin.setSuffix(" 次")
        self.continue_on_error_check = QCheckBox("单步失败后继续")

        order_row = QWidget()
        order_layout = QHBoxLayout(order_row)
        order_layout.setContentsMargins(0, 0, 0, 0)
        order_layout.addWidget(self.sequence_order_edit, 1)
        forward = QPushButton("1→4")
        reverse = QPushButton("4→1")
        forward.clicked.connect(lambda: self.sequence_order_edit.setText("1,2,3,4"))
        reverse.clicked.connect(lambda: self.sequence_order_edit.setText("4,3,2,1"))
        order_layout.addWidget(forward)
        order_layout.addWidget(reverse)

        form.addWidget(QLabel("动作"), 0, 0)
        form.addWidget(self.sequence_action_combo, 0, 1)
        form.addWidget(QLabel("步骤间隔"), 0, 2)
        form.addWidget(self.sequence_interval_spin, 0, 3)
        form.addWidget(QLabel("通道顺序"), 1, 0)
        form.addWidget(order_row, 1, 1, 1, 3)
        form.addWidget(QLabel("循环次数"), 2, 0)
        form.addWidget(self.sequence_repeat_spin, 2, 1)
        form.addWidget(QLabel("容错"), 2, 2)
        form.addWidget(self.continue_on_error_check, 2, 3)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        root.addLayout(form)

        self.sequence_preview = QLabel()
        self.sequence_preview.setObjectName("sequencePreview")
        self.sequence_preview.setProperty("validationState", "valid")
        self.sequence_preview.setWordWrap(True)
        root.addWidget(self.sequence_preview)

        self.sequence_progress = QProgressBar()
        self.sequence_progress.setRange(0, 1)
        self.sequence_progress.setValue(0)
        self.sequence_progress.setFormat("未运行")
        root.addWidget(self.sequence_progress)

        controls = QHBoxLayout()
        self.sequence_start_button = QPushButton("开始序列")
        self.sequence_start_button.setProperty("role", "primary")
        self.sequence_stop_button = QPushButton("停止")
        self.sequence_stop_button.setEnabled(False)
        controls.addWidget(self.sequence_start_button)
        controls.addWidget(self.sequence_stop_button)
        controls.addStretch(1)
        root.addLayout(controls)

        self.sequence_action_combo.currentIndexChanged.connect(self._update_sequence_preview)
        self.sequence_order_edit.textChanged.connect(self._update_sequence_preview)
        self.sequence_repeat_spin.valueChanged.connect(self._update_sequence_preview)
        self.sequence_interval_spin.valueChanged.connect(self._update_sequence_preview)
        self.sequence_start_button.clicked.connect(self._start_sequence)
        self.sequence_stop_button.clicked.connect(self._stop_sequence)
        return box

    def _build_console_tabs(self) -> QTabWidget:
        self.console_tabs = QTabWidget()
        self.console_tabs.setObjectName("consoleTabs")
        tabs_policy = self.console_tabs.sizePolicy()
        tabs_policy.setVerticalPolicy(QSizePolicy.Policy.Expanding)
        self.console_tabs.setSizePolicy(tabs_policy)
        self.console_tabs.setMinimumHeight(230)

        log_page = QWidget()
        log_layout = QVBoxLayout(log_page)
        log_layout.setContentsMargins(8, 8, 8, 8)
        log_actions = QHBoxLayout()
        copy_button = QPushButton("复制选中")
        export_button = QPushButton("导出日志")
        clear_button = QPushButton("清空")
        copy_button.clicked.connect(self.traffic_log_copy_later)
        export_button.clicked.connect(self._export_log)
        clear_button.clicked.connect(lambda: self.traffic_log.clear_entries())
        log_actions.addWidget(copy_button)
        log_actions.addWidget(export_button)
        log_actions.addStretch(1)
        log_actions.addWidget(clear_button)
        self.traffic_log = TrafficLog()
        log_layout.addLayout(log_actions)
        log_layout.addWidget(self.traffic_log, 1)
        self.console_tabs.addTab(log_page, "通信日志")

        raw_page = QWidget()
        raw_layout = QVBoxLayout(raw_page)
        raw_layout.setContentsMargins(10, 10, 10, 10)
        raw_header = QHBoxLayout()
        self.raw_format_combo = QComboBox()
        self.raw_format_combo.addItem("HEX 字节", "hex")
        self.raw_format_combo.addItem("ASCII / UTF-8", "text")
        self.raw_expect_check = QCheckBox("等待响应")
        self.raw_expect_check.setChecked(True)
        self.raw_send_button = QPushButton("发送")
        self.raw_send_button.setProperty("role", "primary")
        raw_header.addWidget(QLabel("格式"))
        raw_header.addWidget(self.raw_format_combo)
        raw_header.addWidget(self.raw_expect_check)
        raw_header.addStretch(1)
        raw_header.addWidget(self.raw_send_button)
        self.raw_input = QPlainTextEdit()
        self.raw_input.setPlaceholderText(
            "HEX 示例：CC DD B0 01 00 00 0D BE 7C\n"
            "输入的是字节内容；选择 ASCII 时会以 UTF-8 编码发送。"
        )
        raw_layout.addLayout(raw_header)
        raw_layout.addWidget(self.raw_input, 1)
        self.raw_send_button.clicked.connect(self._send_raw)
        self.console_tabs.addTab(raw_page, "原始发送")

        info = QTextBrowser()
        info.setOpenExternalLinks(True)
        info.setHtml(
            """
            <h3>CORX CX-5104E-L 协议说明</h3>
            <p><b>科星 16 进制协议</b>：采用原始字节帧，不是 ASCII 十六进制字符串。
            单路控制使用 <code>CC DD A1 01 SH SL EH EL CH CL</code>；状态查询固定为
            <code>CC DD B0 01 00 00 0D BE 7C</code>。</p>
            <p><b>校验</b>：CH 为功能码至结束/使能位各字节之和的低 8 位，CL 为 CH×2 的低 8 位；不是 CRC-16。
            部分 CX-5104E-L 网络固件的 B0 响应使用“正确 CH + 固定 AA 尾字节”，本工具会以蓝色兼容校验状态明确标识。</p>
            <p><b>顺序控制</b>：本工具按用户设置的间隔逐路发送 A1 明确开/关帧，不使用文档中有歧义、且依赖厂商预设时间的 33/35/44 指令。</p>
            <p><b>Modbus TCP</b>：使用标准功能码 01（读线圈）、05（写单线圈）、0F（写多线圈）。
            默认 Unit ID=1、线圈起址=0；不同固件可在连接栏修改。</p>
            <p><b>验证状态</b>：用户提供的 Word 文件名标注“（不推荐）”；
            Modbus 映射来自配套 Windows 软件的静态命令。请先在无危险负载的测试台逐路验证，再投入现场使用。</p>
            """
        )
        self.console_tabs.addTab(info, "协议说明")
        return self.console_tabs

    def traffic_log_copy_later(self) -> None:
        self.traffic_log.copy_selected()

    def _build_status_bar(self) -> None:
        bar = QStatusBar()
        self.status_message = QLabel("就绪")
        self.byte_counter = QLabel("TX 0 B · RX 0 B")
        self.request_status = QLabel("空闲")
        bar.addWidget(self.status_message, 1)
        bar.addPermanentWidget(self.request_status)
        bar.addPermanentWidget(self.byte_counter)
        self.setStatusBar(bar)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("文件")
        export_action = QAction("导出通信日志…", self)
        export_action.triggered.connect(self._export_log)
        file_menu.addAction(export_action)
        file_menu.addSeparator()
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        view_menu = self.menuBar().addMenu("视图")
        self._theme_action_group = QActionGroup(self)
        self._theme_action_group.setExclusive(True)
        self.light_theme_action = QAction("浅色主题", self)
        self.light_theme_action.setCheckable(True)
        self.dark_theme_action = QAction("深色主题", self)
        self.dark_theme_action.setCheckable(True)
        self._theme_action_group.addAction(self.light_theme_action)
        self._theme_action_group.addAction(self.dark_theme_action)
        self.light_theme_action.triggered.connect(
            lambda checked: checked and self._apply_theme(LIGHT_THEME, persist=True)
        )
        self.dark_theme_action.triggered.connect(
            lambda checked: checked and self._apply_theme(DARK_THEME, persist=True)
        )
        view_menu.addAction(self.light_theme_action)
        view_menu.addAction(self.dark_theme_action)
        view_menu.addSeparator()
        reset_layout_action = QAction("恢复默认分区比例", self)
        reset_layout_action.setToolTip("恢复控制区与通信日志的默认高度")
        reset_layout_action.triggered.connect(self._reset_splitter_sizes)
        view_menu.addAction(reset_layout_action)

        help_menu = self.menuBar().addMenu("帮助")
        about_action = QAction("关于", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _toggle_theme(self, checked: bool = False) -> None:
        del checked
        target = DARK_THEME if self._theme_name == LIGHT_THEME else LIGHT_THEME
        self._apply_theme(target, persist=True)

    def _apply_theme(self, theme: object, *, persist: bool) -> None:
        name = normalize_theme(theme)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_application_theme(app, name)
        self._theme_name = name
        self._settings.theme = name
        if hasattr(self, "traffic_log"):
            self.traffic_log.set_theme(name)
        self._sync_theme_controls()
        if persist:
            try:
                self._store.save_theme(name)
            except (OSError, TypeError, ValueError) as exc:
                if hasattr(self, "traffic_log"):
                    self.traffic_log.append_note(f"保存主题设置失败：{exc}", "ERROR")

    def _sync_theme_controls(self) -> None:
        dark = self._theme_name == DARK_THEME
        if hasattr(self, "theme_toggle_button"):
            self.theme_toggle_button.setText("浅色" if dark else "深色")
            self.theme_toggle_button.setToolTip(
                "切换到浅色主题" if dark else "切换到深色主题"
            )
            self.theme_toggle_button.setAccessibleName(
                "切换到浅色主题" if dark else "切换到深色主题"
            )
        if hasattr(self, "light_theme_action"):
            self.light_theme_action.setChecked(not dark)
            self.dark_theme_action.setChecked(dark)

    # ---- worker and timers -----------------------------------------------
    def _build_worker(self) -> None:
        self._worker_thread = QThread(self)
        self._worker_thread.setObjectName("relay-network-worker")
        self._worker = SessionWorker()
        self._worker.moveToThread(self._worker_thread)
        self.session_open_requested.connect(self._worker.open_session)
        self.session_close_requested.connect(self._worker.close_session)
        self.request_execute_requested.connect(self._worker.execute)
        self._worker.connection_changed.connect(self._on_connection_changed)
        self._worker.traffic.connect(self._on_traffic)
        self._worker.request_finished.connect(self._on_request_finished)
        self._worker.request_failed.connect(self._on_request_failed)
        self._worker.stats_changed.connect(self._on_stats_changed)
        self._worker_thread.start()

    def _build_timers(self) -> None:
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(lambda: self._query_all("poll"))
        self._sequence_timer = QTimer(self)
        self._sequence_timer.setSingleShot(True)
        self._sequence_timer.timeout.connect(self._dispatch_next_sequence_step)

    # ---- settings and mode ------------------------------------------------
    def _restore_settings(self) -> None:
        index = self.mode_combo.findData(self._settings.mode)
        self.mode_combo.setCurrentIndex(index if index >= 0 else 0)
        self.host_edit.setText(self._settings.host)
        self.port_spin.setValue(self._settings.port)
        self.timeout_spin.setValue(self._settings.timeout_ms)
        self.retry_spin.setValue(self._settings.retries)
        self.unit_id_spin.setValue(self._settings.unit_id)
        self.coil_base_spin.setValue(self._settings.coil_base)
        sequence_action_index = self.sequence_action_combo.findData(
            self._settings.sequence_action
        )
        self.sequence_action_combo.setCurrentIndex(
            sequence_action_index if sequence_action_index >= 0 else 0
        )
        self.sequence_order_edit.setText(self._settings.sequence_order)
        self.sequence_interval_spin.setValue(self._settings.sequence_interval_ms)
        self.sequence_repeat_spin.setValue(self._settings.sequence_repeats)
        self.continue_on_error_check.setChecked(self._settings.continue_on_error)
        self.poll_interval_spin.setValue(self._settings.auto_poll_ms)
        self.auto_poll_check.setChecked(self._settings.auto_poll_enabled)
        self._populate_profiles()
        self._update_sequence_preview()

    def _restore_ui_state(self) -> None:
        self.control_panel.setMinimumHeight(self.control_panel.minimumSizeHint().height())
        geometry, splitter_state = self._store.load_ui_state()
        if geometry.isEmpty() or not self.restoreGeometry(geometry):
            self._apply_default_window_geometry()

        if splitter_state.isEmpty() or not self.main_splitter.restoreState(splitter_state):
            self._reset_splitter_sizes()
            QTimer.singleShot(0, self._reset_splitter_sizes)

    def _apply_default_window_geometry(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(1280, 800)
            return
        available = screen.availableGeometry()
        width = min(1280, max(self.minimumWidth(), int(available.width() * 0.78)))
        height = min(840, max(self.minimumHeight(), int(available.height() * 0.80)))
        width = min(width, available.width())
        height = min(height, available.height())
        self.resize(width, height)
        self.move(
            available.x() + (available.width() - width) // 2,
            available.y() + (available.height() - height) // 2,
        )

    def _reset_splitter_sizes(self, checked: bool = False) -> None:
        del checked
        self.main_splitter.setSizes([290, 230])

    def _populate_profiles(self) -> None:
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for profile in self._profile_store.profiles:
            self.profile_combo.addItem(profile.name, profile.profile_id)
            self.profile_combo.setItemData(
                self.profile_combo.count() - 1,
                f"{profile.name} · {profile.host}:{profile.port}",
                Qt.ItemDataRole.ToolTipRole,
            )
        selected = self.profile_combo.findData(self._profile_store.last_profile_id)
        if selected < 0 and self.profile_combo.count():
            selected = 0
        self.profile_combo.setCurrentIndex(selected)
        self.profile_combo.blockSignals(False)
        if selected >= 0:
            profile = self._profile_store.get(str(self.profile_combo.itemData(selected)))
            if profile is not None:
                self._apply_profile(profile)
        if self._profile_store.load_warning:
            self.traffic_log.append_note(self._profile_store.load_warning, "WARN")

    def _apply_profile(self, profile: DeviceProfile) -> None:
        self._profile_applying = True
        try:
            index = self.mode_combo.findData(profile.mode)
            self.mode_combo.setCurrentIndex(index if index >= 0 else 0)
            self.host_edit.setText(profile.host)
            self.port_spin.setValue(profile.port)
            self.timeout_spin.setValue(profile.timeout_ms)
            self.retry_spin.setValue(profile.retries)
            self.unit_id_spin.setValue(profile.unit_id)
            self.coil_base_spin.setValue(profile.coil_base)
            self._active_profile_id = profile.profile_id
            self._last_mode = profile.mode
        finally:
            self._profile_applying = False
        self.profile_file_label.setText(
            f"已加载 {profile.name}；启动时自动恢复上次选择"
        )
        self.profile_file_label.setToolTip(str(self._profile_store.path))
        self._communication_verified = False
        self._last_response_at = ""
        self._last_rtt_ms = None
        for card in self.relay_cards.values():
            card.set_state("unknown", f"已加载 {profile.name}，尚未连接")
        self._set_connection_visual(
            "disconnected", f"当前配置：{profile.name} · {profile.host}:{profile.port} · 未连接"
        )

    def _profile_from_fields(self, profile_id: str) -> DeviceProfile:
        existing = self._profile_store.get(profile_id)
        if existing is None:
            raise ValueError("找不到当前设备配置")
        return DeviceProfile(
            profile_id=existing.profile_id,
            name=existing.name,
            host=self.host_edit.text().strip(),
            port=self.port_spin.value(),
            mode=self.current_mode,
            timeout_ms=self.timeout_spin.value(),
            retries=self.retry_spin.value(),
            unit_id=self.unit_id_spin.value(),
            coil_base=self.coil_base_spin.value(),
        )

    def _save_active_profile(self, checked: bool = False, *, silent: bool = False) -> bool:
        del checked
        if self._active_profile_id is None:
            return False
        try:
            profile = self._profile_from_fields(self._active_profile_id)
            self._profile_store.upsert(profile)
            self._profile_store.select(profile.profile_id)
            self._profile_store.save()
        except (OSError, TypeError, ValueError) as exc:
            if not silent:
                self._warn("保存配置失败", str(exc))
            return False
        index = self.profile_combo.findData(profile.profile_id)
        if index >= 0:
            self.profile_combo.setItemText(index, profile.name)
            self.profile_combo.setItemData(
                index,
                f"{profile.name} · {profile.host}:{profile.port}",
                Qt.ItemDataRole.ToolTipRole,
            )
        self.profile_file_label.setText(f"已保存 {profile.name} · {profile.host}")
        self.profile_file_label.setToolTip(str(self._profile_store.path))
        if not silent:
            self.status_message.setText(f"设备配置已保存：{self._profile_store.path}")
            self.traffic_log.append_note(f"已保存设备配置：{profile.name} · {profile.host}")
        return True

    def _on_profile_changed(self, index: int) -> None:
        if self._restoring or self._profile_applying or index < 0:
            return
        profile_id = str(self.profile_combo.itemData(index))
        if self._active_profile_id and self._active_profile_id != profile_id:
            self._save_active_profile(silent=True)
        profile = self._profile_store.get(profile_id)
        if profile is None:
            return
        self._apply_profile(profile)
        try:
            self._profile_store.select(profile_id)
            self._profile_store.save()
        except (OSError, TypeError, ValueError) as exc:
            self.traffic_log.append_note(f"保存上次使用配置失败：{exc}", "ERROR")

    def _collect_settings(self) -> AppSettings:
        return AppSettings(
            host=self.host_edit.text().strip(),
            port=self.port_spin.value(),
            mode=self.current_mode,
            timeout_ms=self.timeout_spin.value(),
            retries=self.retry_spin.value(),
            unit_id=self.unit_id_spin.value(),
            coil_base=self.coil_base_spin.value(),
            sequence_action=str(self.sequence_action_combo.currentData()),
            sequence_order=self.sequence_order_edit.text().strip(),
            sequence_interval_ms=self.sequence_interval_spin.value(),
            sequence_repeats=self.sequence_repeat_spin.value(),
            continue_on_error=self.continue_on_error_check.isChecked(),
            auto_poll_enabled=self.auto_poll_check.isChecked(),
            auto_poll_ms=self.poll_interval_spin.value(),
            theme=self._theme_name,
        )

    @property
    def current_mode(self) -> str:
        return str(self.mode_combo.currentData())

    def _on_mode_changed(self) -> None:
        mode = self.current_mode
        if not self._restoring and not self._profile_applying and not self._connected:
            old_default = DEFAULT_PORTS.get(self._last_mode, 50000)
            if self.port_spin.value() == old_default:
                self.port_spin.setValue(DEFAULT_PORTS.get(mode, 50000))
        self._last_mode = mode
        modbus = mode == "modbus_tcp"
        for widget in (
            self.unit_id_label,
            self.unit_id_spin,
            self.coil_base_label,
            self.coil_base_spin,
        ):
            widget.setVisible(modbus)
        if mode not in CONTROL_MODES:
            self.unlock_check.setChecked(False)
        self._update_permissions()

    # ---- connection -------------------------------------------------------
    def _toggle_connection(self) -> None:
        if self._connected:
            self._disconnect()
            return
        host = self.host_edit.text().strip()
        if not host or re.search(r"\s", host):
            self._warn("连接参数", "请输入有效的目标 IP 或主机名（不能包含空格）。")
            return
        self.connect_button.setEnabled(False)
        self._save_active_profile(silent=True)
        self.profile_combo.setEnabled(False)
        self.save_profile_button.setEnabled(False)
        for widget in (self.mode_combo, self.host_edit, self.port_spin):
            widget.setEnabled(False)
        self.status_message.setText("正在连接…")
        self._set_connection_visual(
            "connecting", f"正在连接 {host}:{self.port_spin.value()}…"
        )
        self.traffic_log.append_note(
            f"连接 {MODE_LABELS[self.current_mode]} {host}:{self.port_spin.value()}"
        )
        self.session_open_requested.emit(
            {
                "mode": self.current_mode,
                "host": host,
                "port": self.port_spin.value(),
                "timeout_ms": self.timeout_spin.value(),
            }
        )

    def _disconnect(self) -> None:
        self._stop_sequence(silent=True)
        self._poll_timer.stop()
        if self._busy:
            self._worker.abort()
        self.session_close_requested.emit()
        self.status_message.setText("正在断开…")
        self._set_connection_visual("connecting", "正在断开连接…")

    def _on_connection_changed(self, connected: bool, message: str) -> None:
        self._connected = connected
        self._communication_verified = False
        self._last_response_at = ""
        self._last_rtt_ms = None
        self._logged_protocol_messages.clear()
        self._busy = False
        self._current_request = None
        self.connect_button.setEnabled(True)
        self.connect_button.setText("断开" if connected else "连接")
        self.unlock_check.setChecked(False)
        if connected:
            transport = "UDP 已就绪" if self.current_mode.endswith("udp") else "网络已连接"
            if self.current_mode in CONTROL_MODES:
                detail = f"{transport}，正在查询继电器以验证通讯…"
            else:
                detail = f"{transport}，发送数据并收到响应后确认通讯正常。"
            self._set_connection_visual("verifying", detail)
        elif message.startswith("已断开"):
            self._set_connection_visual("disconnected", "通讯状态：未连接")
        else:
            self._set_connection_visual("error", f"连接失败：{message}")
        for widget in (self.mode_combo, self.host_edit, self.port_spin):
            widget.setEnabled(not connected)
        self.profile_combo.setEnabled(not connected)
        self.save_profile_button.setEnabled(not connected)
        self.status_message.setText(message)
        self.traffic_log.append_note(message, "INFO" if connected else "WARN")
        if not connected:
            self._poll_timer.stop()
            for card in self.relay_cards.values():
                card.set_state("unknown", "连接断开，状态已失效")
        self._update_permissions()
        self._update_poll_timer()
        if connected and self.current_mode in CONTROL_MODES:
            QTimer.singleShot(80, lambda: self._query_all("connect"))

    def _on_unlock_changed(self, unlocked: bool) -> None:
        if unlocked:
            self.traffic_log.append_note("控制已解锁；请确认现场负载安全。", "WARN")
        self._update_permissions()

    # ---- operations -------------------------------------------------------
    def _query_channel(self, channel: int) -> None:
        self._query_all("manual", channel=channel)

    def _query_all(self, source: str, channel: int | None = None) -> bool:
        if not self._connected or self._busy or self.current_mode not in CONTROL_MODES:
            return False
        return self._dispatch_operation(
            operation="query",
            source=source,
            channel=channel,
            label="查询全部继电器" if channel is None else f"查询继电器 {channel}",
        )

    def _set_channel(self, channel: int, state: bool) -> None:
        if not self._control_allowed():
            return
        self._dispatch_operation(
            operation="set",
            source="manual",
            channel=channel,
            target_state=state,
            label=f"{'开启' if state else '关闭'}继电器 {channel}",
        )

    def _confirm_all_on(self) -> None:
        if not self._control_allowed():
            return
        answer = QMessageBox.question(
            self,
            "确认全部开启",
            "将同时开启 1–4 路继电器。请确认现场负载允许，是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._dispatch_operation(
                operation="set_all",
                source="manual",
                target_state=True,
                label="全部开启",
            )

    def _emergency_all_off(self) -> None:
        if not self._connected or self.current_mode not in CONTROL_MODES:
            return
        self._stop_sequence(silent=True)
        if self._busy:
            self._emergency_pending = True
            self.traffic_log.append_note("紧急全关已排到当前请求之后。", "WARN")
            return
        self._emergency_pending = False
        self._dispatch_operation(
            operation="set_all",
            source="emergency",
            target_state=False,
            label="紧急全部关闭",
        )

    def _dispatch_operation(
        self,
        *,
        operation: str,
        source: str,
        label: str,
        channel: int | None = None,
        target_state: bool | None = None,
        raw_payload: bytes | None = None,
        expect_response: bool = True,
    ) -> bool:
        if self._busy or not self._connected:
            return False
        try:
            transaction_id = self._next_transaction_id()
            request = self._protocol.build_request(
                mode=self.current_mode,
                operation=operation,
                channel=channel,
                state=target_state,
                unit_id=self.unit_id_spin.value(),
                coil_base=self.coil_base_spin.value(),
                transaction_id=transaction_id,
                raw_payload=raw_payload,
                expect_response=expect_response,
            )
        except (ProtocolError, ValueError) as exc:
            self._warn("无法生成命令", str(exc))
            return False

        request.update(
            {
                "id": next(self._request_ids),
                "source": source,
                "operation": operation,
                "channel": channel,
                "target_state": target_state,
                "label": label,
                "mode": self.current_mode,
                "timeout_ms": self.timeout_spin.value(),
                "retries": self.retry_spin.value() if operation != "raw" else 0,
                "started_at": time.monotonic(),
            }
        )
        self._busy = True
        self._current_request = request
        self.request_status.setText(label)
        if channel in self.relay_cards:
            self.relay_cards[channel].set_state("busy", label)
        self._update_permissions()
        self.request_execute_requested.emit(request)
        return True

    def _on_request_finished(self, result: dict[str, Any]) -> None:
        request = self._current_request
        if request is None or result.get("id") != request.get("id"):
            self.traffic_log.append_note("收到已过期请求的响应，已忽略状态更新。", "WARN")
            return
        try:
            parsed = self._protocol.parse_response(
                mode=str(request["mode"]),
                request=request,
                response=bytes(result.get("response", b"")),
            )
        except DeviceRejectedError as exc:
            elapsed_ms = (time.monotonic() - float(request["started_at"])) * 1000
            self._mark_device_rejected(elapsed_ms, str(exc))
            self._finish_failed_request(
                request, str(exc), mark_communication_failure=False
            )
            return
        except (ProtocolError, ValueError) as exc:
            self._finish_failed_request(request, f"响应解析失败：{exc}")
            return

        verification = str(parsed.get("verification", "verified"))
        states = parsed.get("states")
        if states is not None:
            for channel, state in enumerate(states[:4], start=1):
                if verification == "checksum_omitted":
                    card_state = "on_unverified" if state else "off_unverified"
                else:
                    card_state = "on" if state else "off"
                self.relay_cards[channel].set_state(card_state)
        elif request["operation"] in {"set", "set_all"}:
            target = bool(request["target_state"])
            channels = (
                [request["channel"]]
                if request["operation"] == "set"
                else list(self.relay_cards)
            )
            for channel in channels:
                if channel in self.relay_cards:
                    self.relay_cards[channel].set_state("on" if target else "off")

        warnings = [str(warning) for warning in parsed.get("warnings", [])]
        notices = [str(notice) for notice in parsed.get("notices", [])]
        for warning in warnings:
            message_key = f"warning:{warning}"
            if message_key not in self._logged_protocol_messages:
                self.traffic_log.append_note(warning, "WARN")
                self._logged_protocol_messages.add(message_key)
        notice_codes = [str(code) for code in parsed.get("notice_codes", [])]
        for index, notice in enumerate(notices):
            code = notice_codes[index] if index < len(notice_codes) else notice
            message_key = f"notice:{code}"
            if message_key not in self._logged_protocol_messages:
                self.traffic_log.append_note(notice, "INFO")
                self._logged_protocol_messages.add(message_key)
        if bytes(result.get("response", b"")):
            elapsed_ms = (time.monotonic() - float(request["started_at"])) * 1000
            if verification == "checksum_omitted":
                detail = notices[0] if notices else "B0 状态帧未提供校验。"
                self._mark_checksum_omitted(elapsed_ms, detail)
            elif verification == "checksum_first_byte":
                detail = notices[0] if notices else "B0 首校验字节有效，尾字节为 AA。"
                self._mark_checksum_compatible(elapsed_ms, detail)
            elif warnings:
                self._mark_communication_warning(elapsed_ms, warnings[0])
            elif request["operation"] == "raw":
                self._mark_peer_response(elapsed_ms)
            else:
                self._mark_communication_success(elapsed_ms)
        if verification == "checksum_omitted":
            self.status_message.setText(f"{request['label']}完成（固件未提供 B0 校验）")
        elif verification == "checksum_first_byte":
            self.status_message.setText(f"{request['label']}成功（B0 兼容校验）")
        else:
            self.status_message.setText(f"{request['label']}成功")
        self._finish_request_common()
        self._after_request_completion(request, success=True)

    def _on_request_failed(self, result: dict[str, Any]) -> None:
        request = self._current_request
        if request is None or result.get("id") != request.get("id"):
            self.traffic_log.append_note("收到已过期请求的失败结果，已忽略。", "WARN")
            return
        self._finish_failed_request(request, str(result.get("error", "请求失败")))

    def _finish_failed_request(
        self,
        request: dict[str, Any],
        error: str,
        *,
        mark_communication_failure: bool = True,
    ) -> None:
        channel = request.get("channel")
        if channel in self.relay_cards:
            self.relay_cards[channel].set_state("error", error)
        self.status_message.setText(error)
        self.traffic_log.append_note(f"{request.get('label', '请求')}失败：{error}", "ERROR")
        if self._connected and mark_communication_failure:
            self._mark_communication_failure(error)
        self._finish_request_common()
        self._after_request_completion(request, success=False)

    def _finish_request_common(self) -> None:
        self._busy = False
        self._current_request = None
        self.request_status.setText("空闲")
        self._update_permissions()

    def _after_request_completion(self, request: dict[str, Any], success: bool) -> None:
        if self._emergency_pending:
            self._emergency_pending = False
            QTimer.singleShot(0, self._emergency_all_off)
            return
        if request.get("source") == "sequence" and self._sequence_running:
            if success or self.continue_on_error_check.isChecked():
                self._sequence_index += 1
                self.sequence_progress.setValue(self._sequence_index)
                self._sequence_timer.start(self.sequence_interval_spin.value())
            else:
                self._stop_sequence(reason="序列因单步失败而停止")

    def _control_allowed(self) -> bool:
        if not self._connected or self.current_mode not in CONTROL_MODES:
            return False
        if not self.unlock_check.isChecked():
            self._warn("控制已锁定", "请先勾选连接栏中的“允许控制”。")
            return False
        return not self._busy

    # ---- sequence ---------------------------------------------------------
    def _parse_sequence_order(self) -> list[int]:
        text = self.sequence_order_edit.text().strip()
        tokens = [token for token in re.split(r"[\s,，;；>→-]+", text) if token]
        if not tokens:
            raise ValueError("请输入至少一个通道")
        try:
            order = [int(token) for token in tokens]
        except ValueError as exc:
            raise ValueError("通道顺序只能包含 1–4 和分隔符") from exc
        if any(channel not in self.relay_cards for channel in order):
            raise ValueError("通道必须在 1–4 范围内")
        if len(order) != len(set(order)):
            raise ValueError("同一循环中不能重复通道")
        return order

    def _create_sequence_steps(self) -> list[tuple[int, bool]]:
        order = self._parse_sequence_order()
        action = str(self.sequence_action_combo.currentData())
        if action == "open":
            one_cycle = [(channel, True) for channel in order]
        elif action == "close":
            one_cycle = [(channel, False) for channel in order]
        else:
            one_cycle = [(channel, True) for channel in order]
            one_cycle.extend((channel, False) for channel in reversed(order))
        return one_cycle * self.sequence_repeat_spin.value()

    def _update_sequence_preview(self) -> None:
        try:
            steps = self._create_sequence_steps()
            preview = " → ".join(
                f"{channel}{'开' if state else '关'}" for channel, state in steps[:12]
            )
            if len(steps) > 12:
                preview += f" → …（共 {len(steps)} 步）"
            estimated_ms = max(0, len(steps) - 1) * self.sequence_interval_spin.value()
            self.sequence_preview.setText(
                f"预览：{preview} · 预计间隔总时长：{estimated_ms / 1000:.1f} 秒"
            )
            self.sequence_preview.setProperty("validationState", "valid")
            refresh_widget_style(self.sequence_preview)
        except ValueError as exc:
            self.sequence_preview.setText(f"序列无效：{exc}")
            self.sequence_preview.setProperty("validationState", "error")
            refresh_widget_style(self.sequence_preview)

    def _start_sequence(self) -> None:
        if not self._control_allowed():
            return
        try:
            steps = self._create_sequence_steps()
        except ValueError as exc:
            self._warn("序列设置", str(exc))
            return
        self._sequence_steps = steps
        self._sequence_index = 0
        self._sequence_running = True
        self.sequence_progress.setRange(0, len(steps))
        self.sequence_progress.setValue(0)
        self.sequence_progress.setFormat("%v / %m 步")
        self.sequence_stop_button.setEnabled(True)
        self.traffic_log.append_note(f"开始顺序控制，共 {len(steps)} 步。", "WARN")
        self._update_permissions()
        self._dispatch_next_sequence_step()

    def _dispatch_next_sequence_step(self) -> None:
        if not self._sequence_running:
            return
        if self._sequence_index >= len(self._sequence_steps):
            self._sequence_running = False
            self.sequence_stop_button.setEnabled(False)
            self.sequence_progress.setFormat("完成：%v / %m 步")
            self.traffic_log.append_note("顺序控制已完成。")
            self._update_permissions()
            QTimer.singleShot(100, lambda: self._query_all("sequence_verify"))
            return
        if self._busy:
            self._sequence_timer.start(50)
            return
        channel, state = self._sequence_steps[self._sequence_index]
        label = (
            f"序列 {self._sequence_index + 1}/{len(self._sequence_steps)}："
            f"{'开启' if state else '关闭'}继电器 {channel}"
        )
        self._dispatch_operation(
            operation="set",
            source="sequence",
            channel=channel,
            target_state=state,
            label=label,
        )

    def _stop_sequence(
        self,
        checked: bool = False,
        *,
        silent: bool = False,
        reason: str = "",
    ) -> None:
        del checked
        was_running = self._sequence_running
        self._sequence_running = False
        self._sequence_timer.stop()
        self.sequence_stop_button.setEnabled(False)
        if was_running:
            self.sequence_progress.setFormat("已停止：%v / %m 步")
            if not silent:
                self.traffic_log.append_note(reason or "用户停止了顺序控制。", "WARN")
        self._update_permissions()

    # ---- raw, logging, status --------------------------------------------
    def _send_raw(self) -> None:
        if not self._connected or self._busy:
            return
        try:
            payload = self._protocol.parse_user_payload(
                self.raw_input.toPlainText(), str(self.raw_format_combo.currentData())
            )
        except ProtocolError as exc:
            self._warn("原始数据", str(exc))
            return
        self._dispatch_operation(
            operation="raw",
            source="raw",
            raw_payload=payload,
            expect_response=self.raw_expect_check.isChecked(),
            label="原始发送",
        )

    def _on_traffic(self, direction: str, payload: bytes, label: str) -> None:
        self.traffic_log.append_traffic(direction, bytes(payload), label)

    def _on_stats_changed(self, tx_bytes: int, rx_bytes: int) -> None:
        self._tx_bytes = tx_bytes
        self._rx_bytes = rx_bytes
        self.byte_counter.setText(f"TX {tx_bytes} B · RX {rx_bytes} B")

    def _set_connection_visual(self, state: str, detail: str) -> None:
        presentation = {
            "disconnected": "● 未连接",
            "connecting": "● 连接中",
            "verifying": "● 验证中",
            "ok": "● 通讯正常",
            "peer": "● 对端响应",
            "unverified": "● 固件无校验",
            "partial": "● 兼容校验",
            "warning": "● 需核对",
            "rejected": "● 命令被拒",
            "error": "● 通讯异常",
        }
        normalized_state = state if state in presentation else "disconnected"
        self.connection_badge.setText(presentation[normalized_state])
        self.connection_badge.setProperty("commState", normalized_state)
        self.communication_detail.setText(detail)
        self.communication_detail.setToolTip(detail)
        self.communication_detail.setProperty("commState", normalized_state)
        refresh_widget_style(self.connection_badge)
        refresh_widget_style(self.communication_detail)

    def _mark_communication_success(self, elapsed_ms: float) -> None:
        self._communication_verified = True
        self._last_rtt_ms = elapsed_ms
        self._last_response_at = datetime.now().strftime("%H:%M:%S")
        self._set_connection_visual(
            "ok",
            "通讯状态：继电器响应正常 · "
            f"最近响应 {self._last_response_at} · RTT {elapsed_ms:.0f} ms",
        )

    def _mark_communication_failure(self, error: str) -> None:
        self._communication_verified = False
        self._set_connection_visual(
            "error", f"通讯状态：网络连接已建立，但继电器未正常响应 · {error}"
        )

    def _mark_communication_warning(self, elapsed_ms: float, warning: str) -> None:
        self._communication_verified = False
        self._last_rtt_ms = elapsed_ms
        self._last_response_at = datetime.now().strftime("%H:%M:%S")
        self._set_connection_visual(
            "warning",
            f"收到继电器响应，但校验需要核对 · {self._last_response_at} · "
            f"RTT {elapsed_ms:.0f} ms · {warning}",
        )

    def _mark_checksum_omitted(self, elapsed_ms: float, detail: str) -> None:
        self._communication_verified = False
        self._last_rtt_ms = elapsed_ms
        self._last_response_at = datetime.now().strftime("%H:%M:%S")
        self._set_connection_visual(
            "unverified",
            "B0 状态有效 · 固件未启用校验 · "
            f"{self._last_response_at} · RTT {elapsed_ms:.0f} ms",
        )
        self.communication_detail.setToolTip(detail)

    def _mark_checksum_compatible(self, elapsed_ms: float, detail: str) -> None:
        self._communication_verified = True
        self._last_rtt_ms = elapsed_ms
        self._last_response_at = datetime.now().strftime("%H:%M:%S")
        self._set_connection_visual(
            "partial",
            "通讯状态：继电器响应有效 · B0 首校验通过（固件 AA 尾字节） · "
            f"{self._last_response_at} · RTT {elapsed_ms:.0f} ms",
        )
        self.communication_detail.setToolTip(detail)

    def _mark_peer_response(self, elapsed_ms: float) -> None:
        self._communication_verified = False
        self._last_rtt_ms = elapsed_ms
        self._last_response_at = datetime.now().strftime("%H:%M:%S")
        self._set_connection_visual(
            "peer",
            f"原始模式收到对端数据 · {self._last_response_at} · RTT {elapsed_ms:.0f} ms；"
            "尚未验证对端是继电器。",
        )

    def _mark_device_rejected(self, elapsed_ms: float, error: str) -> None:
        self._communication_verified = True
        self._last_rtt_ms = elapsed_ms
        self._last_response_at = datetime.now().strftime("%H:%M:%S")
        self._set_connection_visual(
            "rejected",
            f"设备通讯可达，但命令被拒绝 · {self._last_response_at} · "
            f"RTT {elapsed_ms:.0f} ms · {error}",
        )

    def _update_poll_timer(self) -> None:
        should_poll = (
            self._connected
            and self.auto_poll_check.isChecked()
            and self.current_mode in CONTROL_MODES
        )
        if should_poll:
            self._poll_timer.start(self.poll_interval_spin.value())
        else:
            self._poll_timer.stop()

    def _update_permissions(self) -> None:
        mode_supported = self.current_mode in CONTROL_MODES
        query_allowed = self._connected and mode_supported and not self._busy
        control_allowed = (
            query_allowed
            and self.unlock_check.isChecked()
            and not self._sequence_running
        )
        for card in getattr(self, "relay_cards", {}).values():
            card.set_permissions(query_allowed, control_allowed)
        if hasattr(self, "query_all_button"):
            self.query_all_button.setEnabled(query_allowed)
            self.all_on_button.setEnabled(control_allowed)
            self.emergency_off_button.setEnabled(self._connected and mode_supported)
            self.sequence_start_button.setEnabled(control_allowed)
            self.sequence_stop_button.setEnabled(self._sequence_running)
            self.raw_send_button.setEnabled(self._connected and not self._busy)
            self.unlock_check.setEnabled(
                self._connected and mode_supported and not self._sequence_running
            )

    def _export_log(self) -> None:
        if not self.traffic_log.entries:
            self._warn("导出日志", "当前没有可导出的通信记录。")
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "导出通信日志",
            "corx-traffic-log.csv",
            "CSV 文件 (*.csv);;所有文件 (*)",
        )
        if not filename:
            return
        try:
            with Path(filename).open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["time", "direction", "operation", "length", "hex"])
                for entry in self.traffic_log.entries:
                    writer.writerow(
                        [
                            entry.timestamp,
                            entry.direction,
                            entry.operation,
                            len(entry.payload),
                            entry.payload.hex(" ").upper(),
                        ]
                    )
        except OSError as exc:
            self._warn("导出失败", str(exc))
            return
        self.status_message.setText(f"日志已导出：{filename}")

    def _next_transaction_id(self) -> int:
        self._transaction_id = (self._transaction_id + 1) & 0xFFFF
        return self._transaction_id

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于",
            f"科星 CX-5104E-L 继电器调试工具 {__version__}\n\n"
            "支持科星 16 进制 TCP/UDP、Modbus TCP 与原始数据调试。\n"
            "这是非官方工具；执行现场控制前请先完成实机验证。",
        )

    def _warn(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)

    # ---- shutdown ---------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt API)
        self._save_active_profile(silent=True)
        save_errors: list[str] = []
        try:
            self._store.save(self._collect_settings())
        except (OSError, TypeError, ValueError) as exc:
            save_errors.append(str(exc))
        self._poll_timer.stop()
        self._sequence_timer.stop()
        self._worker.abort()
        self._worker_thread.quit()
        if not self._worker_thread.wait(2500):
            event.ignore()
            self._warn("正在退出", "网络线程尚未结束，请稍候再关闭窗口。")
            return
        try:
            self._store.save_ui_state(
                self.saveGeometry(), self.main_splitter.saveState()
            )
        except (OSError, TypeError, ValueError) as exc:
            save_errors.append(str(exc))
        if save_errors:
            unique_errors = list(dict.fromkeys(save_errors))
            self._warn("保存设置失败", "\n".join(unique_errors))
        event.accept()
