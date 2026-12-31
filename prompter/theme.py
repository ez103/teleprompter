"""Colours and widget styling."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

BACKDROP = "#15171a"
PANEL = "#1f2226"
EDGE = "#353a41"
TEXT = "#eceef0"
MUTED = "#99a1aa"
RECORD = "#e5382d"
TRIM = "#f0b23c"
GOOD = "#5fc08a"

STYLESHEET = f"""
* {{ font-family: "Segoe UI"; font-size: 14px; color: {TEXT}; }}
QMainWindow, QStackedWidget, QDialog, QMessageBox {{ background: {BACKDROP}; }}
QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="title"] {{ font-size: 22px; font-weight: 600; }}
QLabel[role="clock"] {{ font-family: "Consolas"; font-size: 28px; }}

QFrame#deck {{ background: {PANEL}; border-top: 1px solid {EDGE}; }}

QPlainTextEdit {{
    background: {PANEL}; border: 1px solid {EDGE}; border-radius: 6px;
    padding: 16px; font-size: 18px; selection-background-color: #41618a;
}}
QPlainTextEdit:focus {{ border-color: {MUTED}; }}

QPushButton {{
    background: #2b2f35; border: 1px solid {EDGE}; border-radius: 6px; padding: 8px 16px;
}}
QPushButton:hover {{ background: #363b42; }}
QPushButton:pressed {{ background: #24282d; }}
QPushButton:disabled {{ color: #636a73; background: #22252a; }}
QPushButton:focus {{ border-color: {MUTED}; }}
QPushButton[role="primary"] {{ background: {TEXT}; color: #15171a; border-color: {TEXT}; font-weight: 600; }}
QPushButton[role="primary"]:hover {{ background: #ffffff; }}
QPushButton[role="primary"]:disabled {{ background: #3a3f46; color: #7d858e; border-color: #3a3f46; }}

QComboBox, QDoubleSpinBox, QTimeEdit {{ min-height: 30px; }}

QSlider::groove:horizontal {{ height: 4px; background: {EDGE}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: {TEXT}; }}

QProgressBar {{ background: #2b2f35; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {TEXT}; border-radius: 3px; }}
"""


def apply(app: QApplication) -> None:
    """Fusion draws the inputs from the palette; the stylesheet covers the rest."""
    app.setStyle("Fusion")
    palette = QPalette(QColor("#2b2f35"), QColor(BACKDROP))
    palette.setColor(QPalette.ColorRole.Base, QColor("#2b2f35"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#41618a"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)
