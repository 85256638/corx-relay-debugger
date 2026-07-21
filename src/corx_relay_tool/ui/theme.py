"""Light and dark presentation for the production Qt interface."""

from __future__ import annotations

from typing import Final, Mapping

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget


LIGHT_THEME: Final[str] = "light"
DARK_THEME: Final[str] = "dark"
THEME_NAMES: Final[tuple[str, str]] = (LIGHT_THEME, DARK_THEME)

_PALETTES: Final[dict[str, dict[str, str]]] = {
    LIGHT_THEME: {
        "window": "#edf1f4",
        "canvas": "#f3f5f7",
        "surface": "#ffffff",
        "surface_alt": "#eef3f6",
        "hover": "#eef4f9",
        "pressed": "#e1ebf3",
        "border": "#d7dee6",
        "border_strong": "#bfc9d5",
        "text": "#152235",
        "text_secondary": "#31445a",
        "muted": "#5f7082",
        "disabled_text": "#99a4af",
        "disabled_bg": "#f1f3f5",
        "disabled_border": "#dce1e6",
        "accent": "#1769aa",
        "accent_hover": "#0f5c98",
        "success": "#1b7450",
        "success_button": "#287a52",
        "success_hover": "#226846",
        "danger": "#b23a3a",
        "danger_button": "#b23a3a",
        "danger_hover": "#982f2f",
        "warning": "#8b5b0d",
        "info": "#1769aa",
        "status_bg": "#dfe6ec",
        "grid": "#e4e9ee",
        "alternate": "#f8fafb",
        "safety_bg": "#fff7df",
        "safety_border": "#e3c66b",
        "safety_text": "#6c5411",
        "success_bg": "#eaf7f0",
        "success_border": "#9bcbb3",
        "info_bg": "#edf5fb",
        "info_border": "#a8c8df",
        "error_bg": "#fff0f0",
        "error_border": "#dfa8a8",
        "tx": "#1769aa",
        "rx": "#287a52",
        "log_warning": "#c07316",
        "scroll_handle": "#aab6c2",
    },
    DARK_THEME: {
        "window": "#16191d",
        "canvas": "#1b1f24",
        "surface": "#22272e",
        "surface_alt": "#282e36",
        "hover": "#2d343d",
        "pressed": "#343d47",
        "border": "#3a424c",
        "border_strong": "#535e6b",
        "text": "#e7ecf2",
        "text_secondary": "#cad2dc",
        "muted": "#9ba7b4",
        "disabled_text": "#68737e",
        "disabled_bg": "#252a30",
        "disabled_border": "#333a43",
        "accent": "#3479ad",
        "accent_hover": "#377bae",
        "success": "#58b88b",
        "success_button": "#287a52",
        "success_hover": "#2a7f55",
        "danger": "#ee7b7f",
        "danger_button": "#b84e52",
        "danger_hover": "#c95a5e",
        "warning": "#d3a34f",
        "info": "#67a6d5",
        "status_bg": "#1d2228",
        "grid": "#313841",
        "alternate": "#252b32",
        "safety_bg": "#372f21",
        "safety_border": "#6f5b30",
        "safety_text": "#e4c275",
        "success_bg": "#1d322a",
        "success_border": "#376c55",
        "info_bg": "#1f303d",
        "info_border": "#3e6178",
        "error_bg": "#3a2326",
        "error_border": "#724146",
        "tx": "#69a9dc",
        "rx": "#64be91",
        "log_warning": "#e0ac55",
        "scroll_handle": "#59636f",
    },
}


def normalize_theme(theme: object) -> str:
    value = str(theme).strip().lower()
    return value if value in THEME_NAMES else LIGHT_THEME


def palette_for(theme: object) -> Mapping[str, str]:
    return _PALETTES[normalize_theme(theme)]


def stylesheet_for(theme: object) -> str:
    p = palette_for(theme)
    return f"""
QWidget {{
    color: {p['text']};
    background: {p['canvas']};
    font-size: 13px;
}}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QMainWindow, QDialog {{ background: {p['window']}; }}
QFrame#compactHeader {{ background: transparent; border: 0; }}
QLabel#appTitle {{ color: {p['text']}; background: transparent; }}
QLabel#mutedText {{ color: {p['muted']}; background: transparent; }}
QLabel#relayDetail {{ color: {p['muted']}; background: transparent; font-size: 12px; }}
QLabel#relayState {{ font-weight: 600; }}
QLabel#relayStateDot {{ font-size: 15px; }}
QLabel#safetyNote {{
    color: {p['safety_text']};
    background: {p['safety_bg']};
    border: 1px solid {p['safety_border']};
    border-radius: 4px;
    padding: 3px 7px;
}}
QGroupBox {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 5px;
    margin-top: 8px;
    padding: 7px 8px 7px 8px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
    color: {p['text_secondary']};
}}
QFrame#relayCard {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 5px;
}}
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextBrowser, QTableWidget {{
    color: {p['text']};
    background: {p['surface']};
    border: 1px solid {p['border_strong']};
    border-radius: 4px;
    padding: 4px 6px;
    selection-color: #ffffff;
    selection-background-color: {p['accent']};
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{
    border: 1px solid {p['accent']};
}}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QComboBox QAbstractItemView {{
    color: {p['text']};
    background: {p['surface']};
    border: 1px solid {p['border_strong']};
    selection-color: #ffffff;
    selection-background-color: {p['accent']};
}}
QPushButton {{
    color: {p['text']};
    background: {p['surface']};
    border: 1px solid {p['border_strong']};
    border-radius: 4px;
    padding: 6px 11px;
    min-height: 18px;
    font-weight: 550;
}}
QPushButton:hover {{ background: {p['hover']}; border-color: {p['accent']}; }}
QPushButton:pressed {{ background: {p['pressed']}; }}
QPushButton:disabled {{
    color: {p['disabled_text']};
    background: {p['disabled_bg']};
    border-color: {p['disabled_border']};
}}
QPushButton#themeToggle {{
    background: {p['surface_alt']};
    padding: 4px 9px;
    min-height: 18px;
}}
QPushButton[role="primary"] {{
    color: #ffffff;
    background: {p['accent']};
    border-color: {p['accent']};
}}
QPushButton[role="primary"]:hover {{ background: {p['accent_hover']}; }}
QPushButton[role="danger"] {{
    color: #ffffff;
    background: {p['danger_button']};
    border-color: {p['danger_button']};
}}
QPushButton[role="danger"]:hover {{ background: {p['danger_hover']}; }}
QPushButton[role="safe"] {{
    color: #ffffff;
    background: {p['success_button']};
    border-color: {p['success_button']};
}}
QPushButton[role="safe"]:hover {{ background: {p['success_hover']}; }}
QPushButton[role="primary"]:disabled,
QPushButton[role="danger"]:disabled,
QPushButton[role="safe"]:disabled {{
    color: {p['disabled_text']};
    background: {p['disabled_bg']};
    border-color: {p['disabled_border']};
}}
QCheckBox {{ spacing: 6px; }}
QCheckBox::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {p['border_strong']};
    border-radius: 2px;
    background: {p['surface']};
}}
QCheckBox::indicator:hover {{ border-color: {p['accent']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']}; }}
QCheckBox::indicator:disabled {{
    background: {p['disabled_bg']};
    border-color: {p['disabled_border']};
}}
QTabWidget::pane {{
    border: 1px solid {p['border']};
    background: {p['surface']};
    top: -1px;
}}
QTabBar::tab {{
    color: {p['text_secondary']};
    background: {p['surface_alt']};
    border: 1px solid {p['border']};
    padding: 6px 14px;
    margin-right: 2px;
}}
QTabBar::tab:selected {{
    background: {p['surface']};
    color: {p['accent']};
    border-bottom-color: {p['surface']};
}}
QHeaderView::section {{
    background: {p['surface_alt']};
    color: {p['text_secondary']};
    border: 0;
    border-right: 1px solid {p['border']};
    border-bottom: 1px solid {p['border']};
    padding: 4px 6px;
    font-weight: 600;
}}
QTableWidget {{
    gridline-color: {p['grid']};
    alternate-background-color: {p['alternate']};
    padding: 0;
}}
QTableWidget::item {{ padding: 3px 5px; }}
QTableWidget::item:selected {{ color: #ffffff; background: {p['accent']}; }}
QProgressBar {{
    color: {p['text']};
    border: 1px solid {p['border_strong']};
    border-radius: 3px;
    background: {p['surface_alt']};
    text-align: center;
}}
QProgressBar::chunk {{ background: {p['success_button']}; }}
QMenuBar {{ color: {p['text']}; background: {p['window']}; }}
QMenuBar::item {{ background: transparent; padding: 4px 8px; }}
QMenuBar::item:selected {{ background: {p['hover']}; }}
QMenu {{
    color: {p['text']};
    background: {p['surface']};
    border: 1px solid {p['border']};
}}
QMenu::item {{ padding: 6px 24px 6px 10px; }}
QMenu::item:selected {{ color: #ffffff; background: {p['accent']}; }}
QStatusBar {{ background: {p['status_bg']}; border-top: 1px solid {p['border_strong']}; }}
QSplitter::handle {{ background: {p['border']}; }}
QSplitter::handle:vertical {{ height: 6px; margin: 1px 0; }}
QSplitter::handle:horizontal {{ width: 6px; margin: 0 1px; }}
QSplitter::handle:hover {{ background: {p['border_strong']}; }}
QScrollArea#controlScroll,
QScrollArea#controlScroll > QWidget > QWidget {{ border: 0; background: transparent; }}
QScrollBar:vertical {{
    background: {p['surface_alt']};
    width: 11px;
    margin: 0;
}}
QScrollBar:horizontal {{
    background: {p['surface_alt']};
    height: 11px;
    margin: 0;
}}
QScrollBar::handle {{
    background: {p['scroll_handle']};
    border-radius: 4px;
    min-height: 28px;
    min-width: 28px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QToolTip {{
    color: {p['text']};
    background: {p['surface_alt']};
    border: 1px solid {p['border_strong']};
    padding: 4px;
}}
QLabel#connectionBadge,
QLabel#communicationDetail {{
    border-radius: 4px;
    padding: 4px 7px;
    font-weight: 600;
}}
QLabel#connectionBadge[commState="disconnected"],
QLabel#communicationDetail[commState="disconnected"] {{
    color: {p['muted']}; background: {p['surface_alt']}; border: 1px solid {p['border']};
}}
QLabel#connectionBadge[commState="connecting"],
QLabel#connectionBadge[commState="verifying"],
QLabel#connectionBadge[commState="warning"],
QLabel#connectionBadge[commState="rejected"],
QLabel#communicationDetail[commState="connecting"],
QLabel#communicationDetail[commState="verifying"],
QLabel#communicationDetail[commState="warning"],
QLabel#communicationDetail[commState="rejected"] {{
    color: {p['warning']}; background: {p['safety_bg']}; border: 1px solid {p['safety_border']};
}}
QLabel#connectionBadge[commState="ok"],
QLabel#communicationDetail[commState="ok"] {{
    color: {p['success']}; background: {p['success_bg']}; border: 1px solid {p['success_border']};
}}
QLabel#connectionBadge[commState="peer"],
QLabel#connectionBadge[commState="unverified"],
QLabel#connectionBadge[commState="partial"],
QLabel#communicationDetail[commState="peer"],
QLabel#communicationDetail[commState="unverified"],
QLabel#communicationDetail[commState="partial"] {{
    color: {p['info']}; background: {p['info_bg']}; border: 1px solid {p['info_border']};
}}
QLabel#connectionBadge[commState="error"],
QLabel#communicationDetail[commState="error"] {{
    color: {p['danger']}; background: {p['error_bg']}; border: 1px solid {p['error_border']};
}}
QLabel#sequencePreview {{ border-radius: 4px; padding: 4px; }}
QLabel#sequencePreview[validationState="valid"] {{
    color: {p['muted']}; background: {p['surface_alt']}; border: 1px solid {p['border']};
}}
QLabel#sequencePreview[validationState="error"] {{
    color: {p['danger']}; background: {p['error_bg']}; border: 1px solid {p['error_border']};
}}
QLabel[stateTone="neutral"] {{ color: {p['muted']}; }}
QLabel[stateTone="success"] {{ color: {p['success']}; }}
QLabel[stateTone="info"] {{ color: {p['info']}; }}
QLabel[stateTone="warning"] {{ color: {p['warning']}; }}
QLabel[stateTone="danger"] {{ color: {p['danger']}; }}
"""


def apply_application_theme(app: QApplication, theme: object) -> str:
    name = normalize_theme(theme)
    p = palette_for(name)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(p["window"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(p["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(p["surface"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(p["alternate"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(p["surface_alt"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(p["text"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(p["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(p["surface"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(p["text"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(p["danger"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(p["accent"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(p["muted"]))
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.Text,
        QColor(p["disabled_text"]),
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.ButtonText,
        QColor(p["disabled_text"]),
    )
    app.setPalette(palette)
    app.setProperty("corxTheme", name)
    app.setStyleSheet(stylesheet_for(name))
    return name


def refresh_widget_style(widget: QWidget) -> None:
    """Re-evaluate QSS selectors after changing a dynamic property."""

    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


# Kept as a compatibility constant for callers that only need the default.
APP_STYLESHEET: Final[str] = stylesheet_for(LIGHT_THEME)
