from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QTimer, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow
from .ui.theme import LIGHT_THEME, apply_application_theme
from .version import __version__


def create_application(argv: list[str] | None = None) -> QApplication:
    QCoreApplication.setOrganizationName("corx-tools")
    QCoreApplication.setOrganizationDomain("local.corx-tools")
    QCoreApplication.setApplicationName("corx-relay-debugger")
    QCoreApplication.setApplicationVersion(__version__)

    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    app = QApplication(argv if argv is not None else sys.argv)
    app.setDesktopFileName("corx-relay-debugger")
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)
    bundled_families: list[str] = []
    try:
        font_resource = (
            Path(__file__).resolve().parent
            / "assets"
            / "fonts"
            / "NotoSansCJKsc-Regular.otf"
        )
        font_id = QFontDatabase.addApplicationFont(str(font_resource))
        if font_id >= 0:
            bundled_families = QFontDatabase.applicationFontFamilies(font_id)
    except (FileNotFoundError, OSError):
        # A source-only developer checkout may omit the optional bundled font.
        pass

    available = set(QFontDatabase.families())
    candidates = (
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Source Han Sans SC",
        "WenQuanYi Micro Hei",
        "Microsoft YaHei UI",
        "Microsoft YaHei",
    )
    family = (
        bundled_families[0]
        if bundled_families
        else next((name for name in candidates if name in available), app.font().family())
    )
    app.setFont(QFont(family, 10))
    apply_application_theme(app, LIGHT_THEME)
    return app


def main() -> int:
    app = create_application()
    window = MainWindow()
    window.show()
    if os.environ.get("CORX_SMOKE_TEST") == "1":
        QTimer.singleShot(750, window.close)
    return app.exec()
