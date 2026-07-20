from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .theme import LIGHT_THEME, normalize_theme, palette_for, refresh_widget_style


STATE_PRESENTATION = {
    "unknown": ("未知", "neutral", "尚未查询或连接已中断"),
    "on": ("已开启", "success", "继电器处于导通状态"),
    "off": ("已关闭", "neutral", "继电器处于断开状态"),
    "on_unverified": ("报告开启", "info", "设备报告为开启；状态帧未提供校验"),
    "off_unverified": ("报告关闭", "info", "设备报告为关闭；状态帧未提供校验"),
    "busy": ("执行中", "warning", "正在等待设备响应"),
    "error": ("异常", "danger", "最近一次操作或查询失败"),
}


class RelayCard(QFrame):
    open_requested = Signal(int)
    close_requested = Signal(int)
    query_requested = Signal(int)

    def __init__(self, channel: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.channel = channel
        self._state = "unknown"
        self.setObjectName("relayCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setMinimumHeight(96)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 5, 10, 5)
        root.setSpacing(3)

        top = QHBoxLayout()
        title = QLabel(f"继电器 {channel}")
        title_font = QFont()
        title_font.setPointSize(13)
        title_font.setWeight(QFont.Weight.DemiBold)
        title.setFont(title_font)

        self.state_dot = QLabel("●")
        self.state_dot.setObjectName("relayStateDot")
        self.state_label = QLabel()
        self.state_label.setObjectName("relayState")
        state_row = QHBoxLayout()
        state_row.setSpacing(5)
        state_row.addWidget(self.state_dot)
        state_row.addWidget(self.state_label)
        top.addWidget(title)
        top.addStretch(1)
        top.addLayout(state_row)
        root.addLayout(top)

        self.detail_label = QLabel()
        self.detail_label.setObjectName("relayDetail")
        self.detail_label.setWordWrap(True)
        root.addWidget(self.detail_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.open_button = QPushButton("开启")
        self.open_button.setProperty("role", "safe")
        self.close_button = QPushButton("关闭")
        self.query_button = QPushButton("查询")
        self.open_button.setAccessibleName(f"开启继电器 {channel}")
        self.close_button.setAccessibleName(f"关闭继电器 {channel}")
        self.query_button.setAccessibleName(f"查询继电器 {channel}")
        buttons.addWidget(self.open_button)
        buttons.addWidget(self.close_button)
        buttons.addWidget(self.query_button)
        root.addLayout(buttons)

        self.open_button.clicked.connect(lambda: self.open_requested.emit(self.channel))
        self.close_button.clicked.connect(lambda: self.close_requested.emit(self.channel))
        self.query_button.clicked.connect(lambda: self.query_requested.emit(self.channel))
        self.set_state("unknown")
        self.set_permissions(False, False)

    def set_state(self, state: str, detail: str | None = None) -> None:
        self._state = state if state in STATE_PRESENTATION else "unknown"
        text, tone, default_detail = STATE_PRESENTATION[self._state]
        self.state_label.setText(text)
        self.state_label.setProperty("stateTone", tone)
        self.state_dot.setProperty("stateTone", tone)
        refresh_widget_style(self.state_label)
        refresh_widget_style(self.state_dot)
        self.detail_label.setText(detail or default_detail)

    def set_permissions(self, query_enabled: bool, control_enabled: bool) -> None:
        self.query_button.setEnabled(query_enabled)
        self.open_button.setEnabled(control_enabled)
        self.close_button.setEnabled(control_enabled)


@dataclass
class TrafficEntry:
    timestamp: str
    direction: str
    operation: str
    payload: bytes


class TrafficLog(QTableWidget):
    MAX_ROWS = 5000

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(0, 5, parent)
        self.setObjectName("trafficLog")
        self.setHorizontalHeaderLabels(["时间", "方向", "操作", "字节", "数据"])
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(24)
        self.setMinimumHeight(120)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.setSortingEnabled(False)
        self._entries: list[TrafficEntry] = []
        self._theme = LIGHT_THEME
        self._colors = palette_for(self._theme)
        QShortcut(QKeySequence.StandardKey.Copy, self, activated=self.copy_selected)

    @property
    def entries(self) -> tuple[TrafficEntry, ...]:
        return tuple(self._entries)

    def append_traffic(self, direction: str, payload: bytes, operation: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        entry = TrafficEntry(timestamp, direction, operation, payload)
        self._entries.append(entry)
        if len(self._entries) > self.MAX_ROWS:
            self._entries.pop(0)
            self.removeRow(0)

        row = self.rowCount()
        self.insertRow(row)
        color = self._direction_color(direction)
        values = [
            timestamp,
            direction,
            operation,
            str(len(payload)),
            payload.hex(" ").upper(),
        ]
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            if column == 1:
                item.setForeground(color)
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            if column in (1, 3):
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.setItem(row, column, item)
        self.scrollToBottom()

    def append_note(self, message: str, level: str = "INFO") -> None:
        self.append_traffic(level, message.encode("utf-8"), message)
        row = self.rowCount() - 1
        if row >= 0:
            self.item(row, 4).setText(message)
            self.item(row, 3).setText("—")
            self.item(row, 1).setForeground(self._direction_color(level))

    def set_theme(self, theme: object) -> None:
        self._theme = normalize_theme(theme)
        self._colors = palette_for(self._theme)
        self.setUpdatesEnabled(False)
        try:
            for row, entry in enumerate(self._entries):
                item = self.item(row, 1)
                if item is not None:
                    item.setForeground(self._direction_color(entry.direction))
        finally:
            self.setUpdatesEnabled(True)
            self.viewport().update()

    def _direction_color(self, direction: str) -> QColor:
        key = {
            "TX": "tx",
            "RX": "rx",
            "ERROR": "danger",
            "WARN": "log_warning",
            "INFO": "muted",
        }.get(direction.upper(), "muted")
        return QColor(self._colors[key])

    def clear_entries(self) -> None:
        self._entries.clear()
        self.setRowCount(0)

    def copy_selected(self) -> None:
        rows = sorted({index.row() for index in self.selectedIndexes()})
        if not rows:
            return
        lines: list[str] = []
        for row in rows:
            values = [self.item(row, col).text() for col in range(self.columnCount())]
            lines.append("\t".join(values))
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText("\n".join(lines))
