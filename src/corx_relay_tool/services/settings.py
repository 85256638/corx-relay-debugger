from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QSettings


VALID_MODES = {"legacy_tcp", "legacy_udp", "modbus_tcp", "raw_tcp", "raw_udp"}
VALID_SEQUENCE_ACTIONS = {"open", "close", "cycle"}


@dataclass
class AppSettings:
    host: str = "192.0.2.10"
    port: int = 50000
    mode: str = "legacy_tcp"
    timeout_ms: int = 1200
    retries: int = 1
    unit_id: int = 1
    coil_base: int = 0
    sequence_action: str = "open"
    sequence_order: str = "1,2,3,4"
    sequence_interval_ms: int = 500
    sequence_repeats: int = 1
    continue_on_error: bool = False
    auto_poll_enabled: bool = False
    auto_poll_ms: int = 2000
    theme: str = "light"


class SettingsStore:
    def __init__(self) -> None:
        self._settings = QSettings()

    def load(self) -> AppSettings:
        theme = self._choice_value("ui/theme", "light", {"light", "dark"})
        if theme not in {"light", "dark"}:
            theme = "light"
        return AppSettings(
            host=self._string_value("connection/host", "192.0.2.10"),
            port=self._int_value("connection/port", 50000, 1, 65535),
            mode=self._choice_value("connection/mode", "legacy_tcp", VALID_MODES),
            timeout_ms=self._int_value("connection/timeout_ms", 1200, 100, 10000),
            retries=self._int_value("connection/retries", 1, 0, 3),
            unit_id=self._int_value("modbus/unit_id", 1, 0, 255),
            coil_base=self._int_value("modbus/coil_base", 0, 0, 65531),
            sequence_action=self._choice_value(
                "sequence/action", "open", VALID_SEQUENCE_ACTIONS
            ),
            sequence_order=self._string_value("sequence/order", "1,2,3,4"),
            sequence_interval_ms=self._int_value(
                "sequence/interval_ms", 500, 50, 60000
            ),
            sequence_repeats=self._int_value("sequence/repeats", 1, 1, 999),
            continue_on_error=self._bool_value("sequence/continue_on_error", False),
            auto_poll_enabled=self._bool_value("poll/enabled", False),
            auto_poll_ms=self._int_value("poll/interval_ms", 2000, 500, 60000),
            theme=theme,
        )

    def save(self, values: AppSettings) -> None:
        s = self._settings
        s.setValue("connection/host", values.host)
        s.setValue("connection/port", values.port)
        s.setValue("connection/mode", values.mode)
        s.setValue("connection/timeout_ms", values.timeout_ms)
        s.setValue("connection/retries", values.retries)
        s.setValue("modbus/unit_id", values.unit_id)
        s.setValue("modbus/coil_base", values.coil_base)
        s.setValue("sequence/action", values.sequence_action)
        s.setValue("sequence/order", values.sequence_order)
        s.setValue("sequence/interval_ms", values.sequence_interval_ms)
        s.setValue("sequence/repeats", values.sequence_repeats)
        s.setValue("sequence/continue_on_error", values.continue_on_error)
        s.setValue("poll/enabled", values.auto_poll_enabled)
        s.setValue("poll/interval_ms", values.auto_poll_ms)
        s.setValue("ui/theme", values.theme)
        self._sync_or_raise()

    def save_theme(self, theme: str) -> None:
        value = str(theme).strip().lower()
        self._settings.setValue("ui/theme", value if value in {"light", "dark"} else "light")
        self._sync_or_raise()

    def load_ui_state(self) -> tuple[QByteArray, QByteArray]:
        return (
            self._byte_array_value("ui/window_geometry"),
            self._byte_array_value("ui/main_splitter"),
        )

    def save_ui_state(
        self, window_geometry: QByteArray, splitter_state: QByteArray
    ) -> None:
        self._settings.setValue("ui/window_geometry", window_geometry)
        self._settings.setValue("ui/main_splitter", splitter_state)
        self._sync_or_raise()

    def _string_value(self, key: str, default: str) -> str:
        value = self._settings.value(key, default)
        return default if value is None else str(value)

    def _int_value(self, key: str, default: int, minimum: int, maximum: int) -> int:
        value = self._settings.value(key, default)
        if isinstance(value, bool):
            return default
        try:
            parsed = int(value)
        except (TypeError, ValueError, OverflowError):
            return default
        return parsed if minimum <= parsed <= maximum else default

    def _choice_value(self, key: str, default: str, choices: set[str]) -> str:
        value = self._settings.value(key, default)
        parsed = default if value is None else str(value).strip().lower()
        return parsed if parsed in choices else default

    def _bool_value(self, key: str, default: bool) -> bool:
        value = self._settings.value(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in {0, 1}:
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on"}:
                return True
            if normalized in {"0", "false", "no", "off"}:
                return False
        return default

    def _sync_or_raise(self) -> None:
        self._settings.sync()
        status = self._settings.status()
        if status == QSettings.Status.NoError:
            return
        if status == QSettings.Status.AccessError:
            raise OSError("无法写入应用配置；请检查配置目录权限和磁盘空间")
        raise ValueError("应用配置文件格式无效，无法保存设置")

    def _byte_array_value(self, key: str) -> QByteArray:
        value = self._settings.value(key, QByteArray())
        if isinstance(value, QByteArray):
            return value
        if isinstance(value, (bytes, bytearray)):
            return QByteArray(bytes(value))
        return QByteArray()
