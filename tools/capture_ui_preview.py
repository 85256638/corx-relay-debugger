"""Capture a deterministic README screenshot using the local simulator.

Run from the project root after installing the normal GUI dependencies::

    QT_QPA_PLATFORM=offscreen python tools/capture_ui_preview.py

The script uses a temporary settings directory and only connects to a local
ephemeral TCP port. It never reads or overwrites the operator's saved devices.
"""

from __future__ import annotations

import argparse
import os
import tempfile
import time
from pathlib import Path
from typing import Callable, Sequence

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from corx_relay_tool.app import create_application
from corx_relay_tool.simulator import RelaySimulator
from corx_relay_tool.ui.main_window import MainWindow
from corx_relay_tool.ui.theme import THEME_NAMES


def _wait_until(
    app: QApplication,
    predicate: Callable[[], bool],
    *,
    timeout: float = 4.0,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise TimeoutError("timed out while preparing the UI preview")


def capture(output: Path, theme: str, width: int, height: int) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="corx-ui-preview-") as settings_dir:
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(
            QSettings.Format.IniFormat,
            QSettings.Scope.UserScope,
            settings_dir,
        )
        os.environ["APPDATA"] = settings_dir
        os.environ["XDG_CONFIG_HOME"] = settings_dir
        app = create_application([])
        QSettings().setValue("ui/theme", theme)

        with RelaySimulator(
            legacy_port=0,
            legacy_udp_port=None,
            modbus_port=None,
            initial_mask=0x05,
        ) as simulator:
            window = MainWindow()
            window.resize(width, height)
            window.profile_combo.setItemText(
                window.profile_combo.currentIndex(),
                "本地模拟器 · 127.0.0.1",
            )
            window.host_edit.setText(simulator.legacy_endpoint[0])
            window.port_spin.setValue(simulator.legacy_port)
            window.timeout_spin.setValue(600)
            window.retry_spin.setValue(0)
            window.show()
            app.processEvents()

            window._toggle_connection()
            _wait_until(
                app,
                lambda: window._connected
                and window._communication_verified
                and not window._busy,
            )
            window.profile_combo.setItemText(
                window.profile_combo.currentIndex(),
                "本地模拟器 · 127.0.0.1",
            )
            window.profile_file_label.setText("演示：本地模拟器，不连接真实负载")
            for _ in range(2):
                if not window._query_all("preview"):
                    raise RuntimeError("could not dispatch preview query")
                _wait_until(app, lambda: not window._busy)

            window._reset_splitter_sizes()
            window.traffic_log.clearSelection()
            window.traffic_log.scrollToTop()
            window.traffic_log.setFocus()
            app.processEvents()
            if not window.grab().save(str(output), "PNG"):
                raise OSError(f"could not save preview to {output}")

            window._disconnect()
            _wait_until(app, lambda: not window._connected)
            window.close()
            app.processEvents()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Capture the README UI preview")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/ui-preview.png"),
        help="PNG output path (default: docs/ui-preview.png)",
    )
    parser.add_argument(
        "--theme",
        choices=THEME_NAMES,
        default="light",
        help="theme to capture (default: light)",
    )
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=840)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    capture(args.output.resolve(), args.theme, args.width, args.height)
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
