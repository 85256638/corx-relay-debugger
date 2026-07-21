from __future__ import annotations

import os
import socketserver
import tempfile
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QSettings
except ImportError:  # Core protocol tests remain runnable without the GUI extra.
    QSettings = None


class _ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class _EchoTCPHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        while data := self.request.recv(4096):
            self.request.sendall(data)


class _SilentTCPHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        while self.request.recv(4096):
            pass


class _OmittedChecksumLegacyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        while self.request.recv(4096):
            self.request.sendall(bytes.fromhex("AA BB B0 01 00 00 0D 00 00"))


class _AaTailChecksumLegacyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        frame = bytes.fromhex("AA BB B0 01 00 0F 0D CD AA")
        while self.request.recv(4096):
            self.request.sendall(frame[:4])
            time.sleep(0.01)
            self.request.sendall(frame[4:])


class _CorruptChecksumLegacyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        while self.request.recv(4096):
            self.request.sendall(bytes.fromhex("AA BB B0 01 00 00 0D BF AA"))


class _ValidThenCorruptAaTailLegacyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        responses = (
            bytes.fromhex("AA BB B0 01 00 0F 0D CD AA"),
            bytes.fromhex("AA BB B0 01 00 00 0D BF AA"),
        )
        index = 0
        while self.request.recv(4096):
            self.request.sendall(responses[min(index, len(responses) - 1)])
            index += 1


class _ChangingOmittedChecksumLegacyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        masks = (0x00, 0x01, 0x0F, 0x05)
        index = 0
        while self.request.recv(4096):
            mask = masks[index % len(masks)]
            index += 1
            self.request.sendall(
                bytes((0xAA, 0xBB, 0xB0, 0x01, 0x00, mask, 0x0D, 0x00, 0x00))
            )


class _ThreadedUDPServer(socketserver.ThreadingMixIn, socketserver.UDPServer):
    allow_reuse_address = True
    daemon_threads = True


class _EchoUDPHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        data, sock = self.request
        sock.sendto(data, self.client_address)


@unittest.skipIf(QSettings is None, "PySide6 is not installed")
class MainWindowSimulatorSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from corx_relay_tool.app import create_application

        cls._settings_dir = tempfile.TemporaryDirectory()
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(
            QSettings.Format.IniFormat,
            QSettings.Scope.UserScope,
            cls._settings_dir.name,
        )
        os.environ["APPDATA"] = cls._settings_dir.name
        os.environ["XDG_CONFIG_HOME"] = cls._settings_dir.name
        cls.app = create_application([])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.app.processEvents()
        cls._settings_dir.cleanup()

    def setUp(self) -> None:
        profile_file = (
            Path(self._settings_dir.name)
            / "corx-tools"
            / "corx-relay-debugger"
            / "device_profiles.json"
        )
        if profile_file.exists():
            profile_file.unlink()
        QSettings().clear()

    def wait_until(self, predicate, timeout: float = 4.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(0.01)
        self.fail("timed out waiting for GUI/network state")

    def test_connect_query_control_sequence_and_emergency_off(self) -> None:
        from corx_relay_tool.simulator import RelaySimulator
        from corx_relay_tool.ui.main_window import MainWindow

        with RelaySimulator(legacy_port=0, modbus_port=None) as simulator:
            window = MainWindow()
            window.host_edit.setText(simulator.legacy_endpoint[0])
            window.port_spin.setValue(simulator.legacy_port)
            window.timeout_spin.setValue(600)
            window.retry_spin.setValue(0)
            window.show()

            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and all(card._state == "off" for card in window.relay_cards.values())
            )
            self.assertEqual(window.connect_button.text(), "断开")
            self.assertTrue(window._communication_verified)
            self.assertIn("通讯正常", window.connection_badge.text())
            self.assertEqual(
                tuple(card._state for card in window.relay_cards.values()),
                ("off", "off", "off", "off"),
            )

            window._apply_theme("dark", persist=False)
            self.app.processEvents()
            self.assertTrue(window._connected)
            self.assertTrue(window._communication_verified)
            self.assertEqual(window.connect_button.text(), "断开")
            self.assertEqual(
                tuple(card._state for card in window.relay_cards.values()),
                ("off", "off", "off", "off"),
            )
            window._apply_theme("light", persist=False)
            self.app.processEvents()

            window.unlock_check.setChecked(True)
            self.assertTrue(window.relay_cards[1].open_button.isEnabled())
            window._set_channel(1, True)
            self.wait_until(lambda: not window._busy and simulator.state.mask == 0x01)
            self.assertEqual(window.relay_cards[1]._state, "on")

            window.sequence_order_edit.setText("1,2,3,4")
            window.sequence_interval_spin.setValue(50)
            window.sequence_repeat_spin.setValue(1)
            window.sequence_action_combo.setCurrentIndex(0)
            window._start_sequence()
            self.wait_until(
                lambda: not window._sequence_running
                and not window._busy
                and simulator.state.mask == 0x0F,
                timeout=6,
            )

            window._emergency_all_off()
            self.wait_until(lambda: not window._busy and simulator.state.mask == 0)
            self.assertGreaterEqual(len(window.traffic_log.entries), 10)

            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
            self.assertFalse(window._worker_thread.isRunning())

    def test_profile_defaults_save_and_restart_restore(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        window = MainWindow()
        self.assertEqual(window.profile_combo.count(), 3)
        self.assertEqual(window.profile_combo.currentData(), "device-1")
        self.assertEqual(window.host_edit.text(), "192.0.2.10")
        window.profile_combo.setCurrentIndex(window.profile_combo.findData("device-2"))
        self.assertEqual(window.host_edit.text(), "192.0.2.20")
        window.timeout_spin.setValue(1800)
        self.assertTrue(window._save_active_profile(silent=True))
        window.close()
        self.app.processEvents()

        restored = MainWindow()
        self.assertEqual(restored.profile_combo.currentData(), "device-2")
        self.assertEqual(restored.host_edit.text(), "192.0.2.20")
        self.assertEqual(restored.timeout_spin.value(), 1800)
        restored.close()
        self.app.processEvents()

    def test_sequence_and_poll_preferences_restore_after_restart(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        window = MainWindow()
        window.sequence_action_combo.setCurrentIndex(
            window.sequence_action_combo.findData("cycle")
        )
        window.sequence_order_edit.setText("4,2,1")
        window.sequence_interval_spin.setValue(850)
        window.sequence_repeat_spin.setValue(3)
        window.continue_on_error_check.setChecked(True)
        window.poll_interval_spin.setValue(3500)
        window.auto_poll_check.setChecked(True)
        window.close()
        self.app.processEvents()

        restored = MainWindow()
        self.assertEqual(restored.sequence_action_combo.currentData(), "cycle")
        self.assertEqual(restored.sequence_order_edit.text(), "4,2,1")
        self.assertEqual(restored.sequence_interval_spin.value(), 850)
        self.assertEqual(restored.sequence_repeat_spin.value(), 3)
        self.assertTrue(restored.continue_on_error_check.isChecked())
        self.assertEqual(restored.poll_interval_spin.value(), 3500)
        self.assertTrue(restored.auto_poll_check.isChecked())
        restored.close()
        self.app.processEvents()

    def test_invalid_settings_values_fall_back_without_crashing(self) -> None:
        from corx_relay_tool.services.settings import SettingsStore

        saved = QSettings()
        for key in (
            "connection/port",
            "connection/timeout_ms",
            "connection/retries",
            "modbus/unit_id",
            "modbus/coil_base",
            "sequence/interval_ms",
            "sequence/repeats",
            "poll/interval_ms",
        ):
            saved.setValue(key, "损坏的数字")
        saved.setValue("connection/mode", "unsupported")
        saved.setValue("sequence/action", "unsupported")
        saved.setValue("sequence/continue_on_error", "maybe")
        saved.setValue("poll/enabled", "maybe")
        saved.sync()

        values = SettingsStore().load()

        self.assertEqual(values.port, 50000)
        self.assertEqual(values.timeout_ms, 1200)
        self.assertEqual(values.retries, 1)
        self.assertEqual(values.unit_id, 1)
        self.assertEqual(values.coil_base, 0)
        self.assertEqual(values.mode, "legacy_tcp")
        self.assertEqual(values.sequence_action, "open")
        self.assertEqual(values.sequence_interval_ms, 500)
        self.assertEqual(values.sequence_repeats, 1)
        self.assertFalse(values.continue_on_error)
        self.assertFalse(values.auto_poll_enabled)
        self.assertEqual(values.auto_poll_ms, 2000)

    def test_settings_sync_failure_raises_and_close_event_warns(self) -> None:
        from corx_relay_tool.services.settings import AppSettings, SettingsStore
        from corx_relay_tool.ui.main_window import MainWindow

        class FailingSettings:
            def setValue(self, key, value) -> None:
                del key, value

            def sync(self) -> None:
                pass

            def status(self):
                return QSettings.Status.AccessError

        store = SettingsStore()
        store._settings = FailingSettings()
        with self.assertRaisesRegex(OSError, "无法写入应用配置"):
            store.save(AppSettings())

        window = MainWindow()
        warnings: list[tuple[str, str]] = []

        def fail_save(values) -> None:
            del values
            raise OSError("模拟配置目录只读")

        window._store.save = fail_save
        window._warn = lambda title, message: warnings.append((title, message))
        window.close()
        self.app.processEvents()

        self.assertIn(("保存设置失败", "模拟配置目录只读"), warnings)
        self.assertFalse(window._worker_thread.isRunning())

    def test_compact_layout_keeps_four_log_rows_visible(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        window = MainWindow()
        window.resize(1280, 840)
        window.show()
        self.app.processEvents()
        window._reset_splitter_sizes()
        self.app.processEvents()

        self.assertLessEqual(window.compact_header.height(), 38)
        self.assertLessEqual(window.profile_combo.parentWidget().height(), 112)
        self.assertFalse(window.profile_file_label.isVisible())
        for widget in (
            window.safety_note,
            window.theme_toggle_button,
            window.connection_badge,
        ):
            self.assertTrue(window.compact_header.rect().contains(widget.geometry()))

        window.traffic_log.clear_entries()
        samples = (
            ("TX", "查询全部继电器", "CC DD B0 01 00 00 0D BE 7C"),
            ("RX", "继电器状态：1、3 开启", "AA BB B0 01 00 05 0D C3 86"),
            ("TX", "开启继电器 1", "CC DD A1 01 00 01 00 01 A4 48"),
            ("RX", "控制响应", "4F 4B 21 0D 0A"),
            ("TX", "查询全部继电器", "CC DD B0 01 00 00 0D BE 7C"),
            ("RX", "继电器状态：1、3 开启", "AA BB B0 01 00 05 0D C3 86"),
        )
        for direction, operation, payload in samples:
            window.traffic_log.append_traffic(direction, bytes.fromhex(payload), operation)
        window.traffic_log.scrollToTop()
        self.app.processEvents()

        viewport = window.traffic_log.viewport().rect()
        for row in range(4):
            model_index = window.traffic_log.model().index(row, 0)
            self.assertTrue(
                viewport.contains(window.traffic_log.visualRect(model_index)),
                f"日志第 {row + 1} 行在 1280×840 窗口中不可完整看见",
            )
        self.assertGreaterEqual(window.console_tabs.height(), 230)
        self.assertGreaterEqual(window.traffic_log.viewport().height(), 96)
        self.assertLessEqual(max(card.height() for card in window.relay_cards.values()), 145)
        for card in window.relay_cards.values():
            for button in (card.open_button, card.close_button, card.query_button):
                self.assertTrue(
                    card.rect().contains(button.geometry()),
                    f"{button.accessibleName()} 被继电器卡片边界裁切",
                )
        first_row_bottom = max(
            window.relay_cards[channel].geometry().bottom() for channel in (1, 2)
        )
        second_row_top = min(
            window.relay_cards[channel].geometry().top() for channel in (3, 4)
        )
        second_row_bottom = max(
            window.relay_cards[channel].geometry().bottom() for channel in (3, 4)
        )
        self.assertGreater(second_row_top, first_row_bottom)
        self.assertGreater(window.query_all_button.geometry().top(), second_row_bottom)

        screenshot = os.environ.get("CORX_UI_SCREENSHOT")
        if screenshot:
            self.assertTrue(window.grab().save(screenshot))

        window.main_splitter.setSizes([10000, 0])
        self.app.processEvents()
        self.assertFalse(window.main_splitter.childrenCollapsible())
        self.assertGreaterEqual(window.main_splitter.sizes()[1], 230)
        window.close()
        self.app.processEvents()

    def test_light_and_dark_theme_switch_live_and_persist(self) -> None:
        from PySide6.QtGui import QPalette

        from corx_relay_tool.services.settings import SettingsStore
        from corx_relay_tool.ui.main_window import MainWindow

        window = MainWindow()
        window.resize(1280, 840)
        window.show()
        self.app.processEvents()
        window.traffic_log.clear_entries()
        window.traffic_log.append_traffic("TX", b"\x01", "主题颜色测试")
        light_tx = window.traffic_log.item(0, 1).foreground().color().name()
        before_size = window.size()
        before_splitter = window.main_splitter.sizes()

        self.assertEqual(window._theme_name, "light")
        self.assertEqual(self.app.property("corxTheme"), "light")
        self.assertTrue(window.light_theme_action.isChecked())
        self.assertFalse(window.dark_theme_action.isChecked())
        self.assertEqual(window.theme_toggle_button.text(), "深色")

        window.theme_toggle_button.click()
        self.app.processEvents()
        dark_tx = window.traffic_log.item(0, 1).foreground().color().name()
        dark_window = self.app.palette().color(QPalette.ColorRole.Window)
        self.assertEqual(window._theme_name, "dark")
        self.assertEqual(self.app.property("corxTheme"), "dark")
        self.assertTrue(window.dark_theme_action.isChecked())
        self.assertFalse(window.light_theme_action.isChecked())
        self.assertEqual(window.theme_toggle_button.text(), "浅色")
        self.assertLess(dark_window.lightness(), 80)
        self.assertNotEqual(light_tx, dark_tx)
        self.assertEqual(window.size(), before_size)
        self.assertEqual(window.main_splitter.sizes(), before_splitter)
        self.assertEqual(SettingsStore().load().theme, "dark")

        window.close()
        self.app.processEvents()
        restored = MainWindow()
        restored.show()
        self.app.processEvents()
        self.assertEqual(restored._theme_name, "dark")
        self.assertEqual(restored.theme_toggle_button.text(), "浅色")

        restored.theme_toggle_button.click()
        self.app.processEvents()
        self.assertEqual(restored._theme_name, "light")
        self.assertGreater(
            self.app.palette().color(QPalette.ColorRole.Window).lightness(), 180
        )
        restored.close()
        self.app.processEvents()

    def test_invalid_saved_theme_falls_back_to_light(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        QSettings().setValue("ui/theme", "sepia")
        window = MainWindow()
        window.show()
        self.app.processEvents()
        self.assertEqual(window._theme_name, "light")
        self.assertTrue(window.light_theme_action.isChecked())
        window.close()
        self.app.processEvents()

    def test_1150px_remote_window_keeps_controls_and_logs_usable(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        window = MainWindow()
        window.resize(1150, 840)
        window.show()
        self.app.processEvents()
        window._reset_splitter_sizes()
        self.app.processEvents()

        window.traffic_log.clear_entries()
        for index in range(4):
            window.traffic_log.append_note(f"窄窗口日志 {index + 1}")
        window.traffic_log.scrollToTop()
        self.app.processEvents()

        self.assertEqual(window.width(), 1150)
        self.assertEqual(window.control_scroll.horizontalScrollBar().maximum(), 0)
        connection_box = window.profile_combo.parentWidget()
        for widget in (
            window.profile_combo,
            window.host_edit,
            window.port_spin,
            window.connect_button,
            window.unlock_check,
            window.auto_poll_check,
            window.poll_interval_spin,
        ):
            self.assertTrue(
                connection_box.rect().contains(widget.geometry()),
                f"{widget.objectName() or type(widget).__name__} 超出连接面板",
            )
        viewport = window.traffic_log.viewport().rect()
        fourth_row = window.traffic_log.visualRect(window.traffic_log.model().index(3, 0))
        self.assertTrue(viewport.contains(fourth_row))

        screenshot = os.environ.get("CORX_UI_SCREENSHOT_NARROW")
        if screenshot:
            self.assertTrue(window.grab().save(screenshot))
        window.close()
        self.app.processEvents()

    def test_splitter_position_is_restored(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        window = MainWindow()
        window.resize(1280, 820)
        window.show()
        self.app.processEvents()
        window.main_splitter.setSizes([280, 360])
        self.app.processEvents()
        before = window.main_splitter.sizes()
        before_ratio = before[1] / sum(before)
        window.close()
        self.app.processEvents()

        restored = MainWindow()
        restored.show()
        self.app.processEvents()
        after = restored.main_splitter.sizes()
        after_ratio = after[1] / sum(after)
        self.assertAlmostEqual(after_ratio, before_ratio, delta=0.05)
        self.assertGreaterEqual(after[1], 230)
        restored.close()
        self.app.processEvents()

    def test_small_window_scrolls_controls_instead_of_crushing_log(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        window = MainWindow()
        window.resize(1080, 700)
        window.show()
        self.app.processEvents()
        window._reset_splitter_sizes()
        self.app.processEvents()

        self.assertEqual(window.size().width(), 1080)
        self.assertEqual(window.size().height(), 700)
        self.assertGreater(window.control_scroll.verticalScrollBar().maximum(), 0)
        self.assertGreaterEqual(window.main_splitter.sizes()[1], 230)
        self.assertGreaterEqual(window.traffic_log.viewport().height(), 96)

        window.mode_combo.setCurrentIndex(window.mode_combo.findData("modbus_tcp"))
        self.app.processEvents()
        connection_box = window.profile_combo.parentWidget()
        for widget in (
            window.unit_id_label,
            window.unit_id_spin,
            window.coil_base_label,
            window.coil_base_spin,
        ):
            self.assertTrue(widget.isVisible())
            self.assertTrue(
                connection_box.rect().contains(widget.geometry()),
                f"Modbus 参数 {type(widget).__name__} 超出紧凑连接面板",
            )
        window.close()
        self.app.processEvents()

    def test_tcp_socket_connected_but_no_reply_is_not_green(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        server = _ThreadedTCPServer(("127.0.0.1", 0), _SilentTCPHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window = MainWindow()
            window.host_edit.setText("127.0.0.1")
            window.port_spin.setValue(server.server_address[1])
            window.timeout_spin.setValue(100)
            window.retry_spin.setValue(0)
            window.show()
            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and "通讯异常" in window.connection_badge.text()
            )
            self.assertEqual(window.connect_button.text(), "断开")
            self.assertFalse(window._communication_verified)
            self.assertIn("未正常响应", window.communication_detail.text())
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_omitted_checksum_reply_is_clear_and_does_not_spam_warn(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        server = _ThreadedTCPServer(
            ("127.0.0.1", 0), _OmittedChecksumLegacyHandler
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window = MainWindow()
            window.host_edit.setText("127.0.0.1")
            window.port_spin.setValue(server.server_address[1])
            window.timeout_spin.setValue(400)
            window.retry_spin.setValue(0)
            window.show()
            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and "固件无校验" in window.connection_badge.text()
            )
            self.assertEqual(window.connect_button.text(), "断开")
            self.assertFalse(window._communication_verified)
            self.assertEqual(
                tuple(card._state for card in window.relay_cards.values()),
                ("off_unverified",) * 4,
            )
            old_warning_text = " ".join(
                entry.operation for entry in window.traffic_log.entries
            )
            self.assertNotIn("校验不匹配", old_warning_text)
            self.assertNotIn("抓包核实固件", old_warning_text)
            self.assertIn("固件未启用校验", window.communication_detail.text())
            self.assertIn("00 00", window.communication_detail.toolTip())
            window._query_all("test")
            self.wait_until(lambda: not window._busy)
            omitted_notices = [
                entry
                for entry in window.traffic_log.entries
                if entry.direction == "INFO" and "未提供 B0 状态校验" in entry.operation
            ]
            self.assertEqual(len(omitted_notices), 1)
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_changing_omitted_checksum_states_log_one_notice_per_connection(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        server = _ThreadedTCPServer(
            ("127.0.0.1", 0), _ChangingOmittedChecksumLegacyHandler
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window = MainWindow()
            window.host_edit.setText("127.0.0.1")
            window.port_spin.setValue(server.server_address[1])
            window.timeout_spin.setValue(400)
            window.retry_spin.setValue(0)
            window.show()
            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and "固件无校验" in window.connection_badge.text()
            )
            for _ in range(3):
                self.assertTrue(window._query_all("poll"))
                self.wait_until(lambda: not window._busy)

            omitted_notices = [
                entry
                for entry in window.traffic_log.entries
                if entry.direction == "INFO" and "未提供 B0 状态校验" in entry.operation
            ]
            rx_frames = [
                entry for entry in window.traffic_log.entries if entry.direction == "RX"
            ]
            self.assertGreaterEqual(len(rx_frames), 4)
            self.assertEqual(len(omitted_notices), 1)
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_field_aa_tail_reply_is_accepted_and_marked_compatible(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        server = _ThreadedTCPServer(
            ("127.0.0.1", 0), _AaTailChecksumLegacyHandler
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window = MainWindow()
            window.host_edit.setText("127.0.0.1")
            window.port_spin.setValue(server.server_address[1])
            window.timeout_spin.setValue(400)
            window.retry_spin.setValue(0)
            window.show()
            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and "兼容校验" in window.connection_badge.text()
            )
            self.assertEqual(window.connect_button.text(), "断开")
            self.assertTrue(window._communication_verified)
            self.assertEqual(
                tuple(card._state for card in window.relay_cards.values()),
                ("on",) * 4,
            )
            self.assertIn("首校验通过", window.communication_detail.text())
            self.assertIn("CD 9A", window.communication_detail.toolTip())
            self.assertTrue(window._query_all("test"))
            self.wait_until(lambda: not window._busy)
            compatibility_notices = [
                entry
                for entry in window.traffic_log.entries
                if entry.direction == "INFO" and "B0 兼容校验" in entry.operation
            ]
            self.assertEqual(len(compatibility_notices), 1)
            self.assertFalse(
                any(
                    entry.direction == "ERROR" and "checksum mismatch" in entry.operation
                    for entry in window.traffic_log.entries
                )
            )
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_nonzero_corrupt_checksum_is_rejected_without_state_update(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        server = _ThreadedTCPServer(
            ("127.0.0.1", 0), _CorruptChecksumLegacyHandler
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window = MainWindow()
            window.host_edit.setText("127.0.0.1")
            window.port_spin.setValue(server.server_address[1])
            window.timeout_spin.setValue(400)
            window.retry_spin.setValue(0)
            window.show()
            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and "通讯异常" in window.connection_badge.text()
            )
            self.assertFalse(window._communication_verified)
            self.assertTrue(
                all(card._state == "unknown" for card in window.relay_cards.values())
            )
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_corrupt_reply_does_not_replace_previous_compatible_state(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        server = _ThreadedTCPServer(
            ("127.0.0.1", 0), _ValidThenCorruptAaTailLegacyHandler
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window = MainWindow()
            window.host_edit.setText("127.0.0.1")
            window.port_spin.setValue(server.server_address[1])
            window.timeout_spin.setValue(400)
            window.retry_spin.setValue(0)
            window.show()
            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and "兼容校验" in window.connection_badge.text()
            )
            self.assertEqual(
                tuple(card._state for card in window.relay_cards.values()),
                ("on",) * 4,
            )

            self.assertTrue(window._query_all("test"))
            self.wait_until(
                lambda: not window._busy
                and "通讯异常" in window.connection_badge.text()
            )
            self.assertFalse(window._communication_verified)
            self.assertEqual(
                tuple(card._state for card in window.relay_cards.values()),
                ("on",) * 4,
            )
            self.assertIn("checksum mismatch", window.status_message.text())
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_modbus_connect_query_single_and_multiple_coils(self) -> None:
        from corx_relay_tool.simulator import RelaySimulator
        from corx_relay_tool.ui.main_window import MainWindow

        with RelaySimulator(legacy_port=None, modbus_port=0) as simulator:
            window = MainWindow()
            window.mode_combo.setCurrentIndex(window.mode_combo.findData("modbus_tcp"))
            window.host_edit.setText(simulator.modbus_endpoint[0])
            window.port_spin.setValue(simulator.modbus_port)
            window.timeout_spin.setValue(600)
            window.retry_spin.setValue(0)
            window.show()

            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and all(card._state == "off" for card in window.relay_cards.values())
            )
            self.assertEqual(window.connect_button.text(), "断开")
            self.assertTrue(window._communication_verified)
            window.unlock_check.setChecked(True)
            window._set_channel(2, True)
            self.wait_until(lambda: not window._busy and simulator.state.mask == 0x02)

            window._dispatch_operation(
                operation="set_all",
                source="test",
                target_state=True,
                label="全部开启测试",
            )
            self.wait_until(lambda: not window._busy and simulator.state.mask == 0x0F)
            self.assertTrue(all(simulator.coils))

            window._emergency_all_off()
            self.wait_until(lambda: not window._busy and simulator.state.mask == 0)
            self.assertFalse(any(simulator.coils))
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
            self.assertFalse(window._worker_thread.isRunning())

    def test_legacy_udp_query_and_control(self) -> None:
        from corx_relay_tool.simulator import RelaySimulator
        from corx_relay_tool.ui.main_window import MainWindow

        with RelaySimulator(
            legacy_port=None, legacy_udp_port=0, modbus_port=None
        ) as simulator:
            window = MainWindow()
            window.mode_combo.setCurrentIndex(window.mode_combo.findData("legacy_udp"))
            window.host_edit.setText(simulator.legacy_udp_endpoint[0])
            window.port_spin.setValue(simulator.legacy_udp_endpoint[1])
            window.timeout_spin.setValue(600)
            window.retry_spin.setValue(0)
            window.show()

            window._toggle_connection()
            self.wait_until(
                lambda: window._connected
                and not window._busy
                and all(card._state == "off" for card in window.relay_cards.values())
            )
            self.assertEqual(window.connect_button.text(), "断开")
            self.assertTrue(window._communication_verified)
            window.unlock_check.setChecked(True)
            window._set_channel(3, True)
            self.wait_until(lambda: not window._busy and simulator.state.mask == 0x04)
            window._query_all("test")
            self.wait_until(lambda: not window._busy and window.relay_cards[3]._state == "on")
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
            self.assertFalse(window._worker_thread.isRunning())

    def test_raw_tcp_and_udp_echo(self) -> None:
        from corx_relay_tool.ui.main_window import MainWindow

        tcp = _ThreadedTCPServer(("127.0.0.1", 0), _EchoTCPHandler)
        udp = _ThreadedUDPServer(("127.0.0.1", 0), _EchoUDPHandler)
        threads = [
            threading.Thread(target=tcp.serve_forever, daemon=True),
            threading.Thread(target=udp.serve_forever, daemon=True),
        ]
        for thread in threads:
            thread.start()
        try:
            window = MainWindow()
            window.mode_combo.setCurrentIndex(window.mode_combo.findData("raw_tcp"))
            window.host_edit.setText("127.0.0.1")
            window.port_spin.setValue(tcp.server_address[1])
            window.timeout_spin.setValue(600)
            window.show()
            window._toggle_connection()
            self.wait_until(lambda: window._connected)
            window.raw_input.setPlainText("48 65 6C 6C 6F")
            window._send_raw()
            self.wait_until(
                lambda: not window._busy
                and any(
                    entry.direction == "RX" and entry.payload == b"Hello"
                    for entry in window.traffic_log.entries
                )
            )
            window._disconnect()
            self.wait_until(lambda: not window._connected)

            window.mode_combo.setCurrentIndex(window.mode_combo.findData("raw_udp"))
            window.port_spin.setValue(udp.server_address[1])
            window._toggle_connection()
            self.wait_until(lambda: window._connected)
            window.raw_input.setPlainText("UDP 测试")
            window.raw_format_combo.setCurrentIndex(1)
            window._send_raw()
            expected = "UDP 测试".encode()
            self.wait_until(
                lambda: not window._busy
                and any(
                    entry.direction == "RX" and entry.payload == expected
                    for entry in window.traffic_log.entries
                )
            )
            window._disconnect()
            self.wait_until(lambda: not window._connected)
            window.close()
            self.app.processEvents()
        finally:
            tcp.shutdown()
            udp.shutdown()
            tcp.server_close()
            udp.server_close()
            for thread in threads:
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
