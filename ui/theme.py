"""Sistema de diseño: colores por tema y hoja de estilo global."""

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPalette
from PyQt6.QtWidgets import QApplication

THEMES = {
    "dark": {
        "window": "#15171c", "surface": "#1d2027", "raised": "#262a33",
        "hover": "#2f3440", "border": "#323743", "text": "#eef0f4",
        "muted": "#969cab", "accent": "#5b8cff", "accent_hover": "#749eff",
        "accent_soft": "#25304d", "danger": "#ff6b66", "canvas": "#0f1115",
    },
    "light": {
        "window": "#f4f5f8", "surface": "#ffffff", "raised": "#f0f2f6",
        "hover": "#e6e9f0", "border": "#dde1ea", "text": "#1b1e26",
        "muted": "#646b7b", "accent": "#2f6bff", "accent_hover": "#1f59e8",
        "accent_soft": "#e3ebff", "danger": "#d93a35", "canvas": "#e4e7ee",
    },
}

_QSS = """
* {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 13px; outline: none; }}
QWidget {{ color: {text}; }}
QMainWindow, QDialog {{ background: {window}; }}
QToolTip {{ background: {raised}; color: {text}; border: 1px solid {border};
    padding: 5px 8px; }}
QFrame#bar {{ background: {surface}; border: none; border-bottom: 1px solid {border}; }}
QFrame#rail {{ background: {surface}; border: none; border-right: 1px solid {border}; }}
QFrame#side {{ background: {surface}; border: none; border-left: 1px solid {border}; }}
QFrame#card {{ background: {surface}; border: 1px solid {border}; border-radius: 12px; }}
QLabel#title {{ font-size: 22px; font-weight: 600; }}
QLabel#heading {{ font-size: 14px; font-weight: 600; }}
QLabel#muted {{ color: {muted}; font-size: 12px; }}
QPushButton {{ background: {raised}; border: 1px solid {border}; border-radius: 8px;
    padding: 7px 14px; }}
QPushButton:hover {{ background: {hover}; }}
QPushButton:focus {{ border-color: {accent}; }}
QPushButton:disabled {{ color: {muted}; }}
QPushButton#primary {{ background: {accent}; border-color: {accent}; color: #ffffff;
    font-weight: 600; }}
QPushButton#primary:hover {{ background: {accent_hover}; }}
QToolButton {{ background: transparent; border: 1px solid transparent;
    border-radius: 8px; padding: 6px; }}
QToolButton:hover {{ background: {hover}; }}
QToolButton:focus {{ border-color: {accent}; }}
QToolButton:checked {{ background: {accent_soft}; border-color: {accent}; }}
QToolButton#nav {{ padding: 9px 12px; text-align: left; }}
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{ background: {raised};
    border: 1px solid {border}; border-radius: 8px; padding: 6px 8px;
    selection-background-color: {accent}; selection-color: #ffffff; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {accent}; }}
QComboBox QAbstractItemView {{ background: {raised}; border: 1px solid {border};
    selection-background-color: {accent_soft}; selection-color: {text}; }}
QCheckBox {{ spacing: 8px; }}
QListWidget {{ background: transparent; border: none; }}
QListWidget::item {{ border-radius: 10px; padding: 6px; color: {muted}; }}
QListWidget::item:hover {{ background: {hover}; }}
QListWidget::item:selected {{ background: {accent_soft}; color: {text}; }}
QMenu {{ background: {raised}; border: 1px solid {border}; padding: 5px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {accent_soft}; }}
QStatusBar {{ background: {surface}; border-top: 1px solid {border}; }}
QStatusBar QLabel {{ color: {muted}; font-size: 12px; padding: 0 8px; }}
QSlider::groove:horizontal {{ height: 4px; background: {border}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; margin: -5px 0; border-radius: 7px;
    background: {accent}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: {border}; border-radius: 5px; min-height: 28px;
    min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page,
QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
"""


class Theme(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.name = "dark"

    def apply(self, preference):
        name = preference
        if name not in THEMES:
            scheme = QGuiApplication.styleHints().colorScheme()
            name = "light" if scheme == Qt.ColorScheme.Light else "dark"
        self.name = name
        app = QApplication.instance()
        colors = THEMES[name]
        palette = QPalette()
        for role, key in (
                (QPalette.ColorRole.Window, "window"),
                (QPalette.ColorRole.Base, "raised"),
                (QPalette.ColorRole.Button, "raised"),
                (QPalette.ColorRole.Text, "text"),
                (QPalette.ColorRole.WindowText, "text"),
                (QPalette.ColorRole.ButtonText, "text"),
                (QPalette.ColorRole.PlaceholderText, "muted"),
                (QPalette.ColorRole.Highlight, "accent")):
            palette.setColor(role, QColor(colors[key]))
        app.setStyle("Fusion")
        app.setPalette(palette)
        app.setStyleSheet(_QSS.format(**colors))
        self.changed.emit()

    def color(self, key):
        return QColor(THEMES[self.name][key])


theme = Theme()
