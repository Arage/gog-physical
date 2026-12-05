"""Thèmes flat sombre et clair (QSS).

Les couleurs sont lues au moment de l'affichage (``theme.TEXT``…) : ``apply()``
change la palette active, puis la fenêtre est recréée pour tout redessiner.
"""
from __future__ import annotations

PALETTES = {
    "dark": {
        "BG": "#121218", "SURFACE": "#1b1b23", "SURFACE_2": "#24242f", "BORDER": "#2f2f3c",
        "TEXT": "#ececf3", "MUTED": "#9b9bb0", "ACCENT": "#8b5cf6", "ACCENT_HOVER": "#7c4dea",
        "ACCENT_SOFT": "#2c2346", "SUCCESS": "#22c55e", "WARNING": "#f59e0b", "DANGER": "#ef4444",
        "LOG_BG": "#0d0d12", "DISABLED": "#5d5d70",
        "PRIMARY_DISABLED_BG": "#3a3354", "PRIMARY_DISABLED_TEXT": "#8d86a8",
    },
    "light": {
        "BG": "#f4f4f8", "SURFACE": "#ffffff", "SURFACE_2": "#ececf3", "BORDER": "#dcdce6",
        "TEXT": "#1b1b23", "MUTED": "#6b6b80", "ACCENT": "#7c3aed", "ACCENT_HOVER": "#6d28d9",
        "ACCENT_SOFT": "#ede7fd", "SUCCESS": "#16a34a", "WARNING": "#d97706", "DANGER": "#dc2626",
        "LOG_BG": "#fafafc", "DISABLED": "#a3a3b5",
        "PRIMARY_DISABLED_BG": "#d9cff7", "PRIMARY_DISABLED_TEXT": "#8f86ad",
    },
}
THEMES = ("auto", "dark", "light")

NAME = "dark"
BG = SURFACE = SURFACE_2 = BORDER = TEXT = MUTED = ACCENT = ACCENT_HOVER = ACCENT_SOFT = ""
SUCCESS = WARNING = DANGER = LOG_BG = DISABLED = PRIMARY_DISABLED_BG = PRIMARY_DISABLED_TEXT = ""
QSS = ""


def system_theme() -> str:
    """Thème du système (Qt 6.5+), sombre par défaut si inconnu."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        scheme = QGuiApplication.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Light:
            return "light"
    except Exception:
        pass
    return "dark"


def resolve(name: str | None) -> str:
    if name in PALETTES:
        return name
    return system_theme()


def apply(name: str | None) -> str:
    """Active une palette (« auto », « dark » ou « light ») et recalcule la feuille de style."""
    global NAME, QSS
    NAME = resolve(name)
    globals().update(PALETTES[NAME])
    QSS = build_qss()
    return NAME


def is_dark() -> bool:
    return NAME == "dark"


def build_qss() -> str:
    g = globals()
    BG, SURFACE, SURFACE_2, BORDER = g["BG"], g["SURFACE"], g["SURFACE_2"], g["BORDER"]
    TEXT, MUTED, ACCENT, ACCENT_HOVER, ACCENT_SOFT = g["TEXT"], g["MUTED"], g["ACCENT"], g["ACCENT_HOVER"], g["ACCENT_SOFT"]
    DANGER, LOG_BG, DISABLED = g["DANGER"], g["LOG_BG"], g["DISABLED"]
    PRIMARY_DISABLED_BG, PRIMARY_DISABLED_TEXT = g["PRIMARY_DISABLED_BG"], g["PRIMARY_DISABLED_TEXT"]
    from gogphysical.assets import asset
    CHECK = asset("check.png").replace("\\", "/")  # Qt attend des « / » dans url()
    return f"""
* {{
    font-family: "Segoe UI Variable", "Segoe UI", "Inter", "Helvetica Neue", sans-serif;
    font-size: 10pt;
    color: {TEXT};
    outline: none;
}}
QMainWindow, QWidget#Root, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: {BG};
}}
QWidget#Frame {{ background: {BORDER}; }}
QWidget#TitleBar {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
QLabel#TitleLogo {{ font-size: 10.5pt; font-weight: 700; }}
QLabel#TitleLogoAccent {{ color: {ACCENT}; font-size: 10.5pt; font-weight: 700; }}
QPushButton#Caption {{ background: transparent; border: none; border-radius: 0; padding: 0; }}
QWidget#Sidebar {{
    background: {SURFACE};
    border-right: 1px solid {BORDER};
}}
QLabel#Logo {{ font-size: 15pt; font-weight: 700; padding: 6px 4px 18px 4px; }}
QLabel#LogoAccent {{ color: {ACCENT}; font-size: 15pt; font-weight: 700; }}
QPushButton#NavButton {{
    background: transparent; border: none; border-radius: 8px;
    padding: 10px 14px; text-align: left; color: {MUTED}; font-weight: 600;
}}
QPushButton#NavButton:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#NavButton:checked {{ background: {ACCENT_SOFT}; color: {TEXT}; }}

QLabel#H1 {{ font-size: 20pt; font-weight: 700; }}
QLabel#H2 {{ font-size: 13pt; font-weight: 650; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Badge {{
    background: {ACCENT_SOFT}; color: {TEXT}; border-radius: 10px; padding: 2px 10px; font-weight: 600;
}}
QLabel#Cover {{ background: {SURFACE_2}; border-radius: 8px; }}
QFrame#Card {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px;
}}

QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 8px 16px; font-weight: 600;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {DISABLED}; border-color: {BORDER}; }}
QPushButton#Primary {{ background: {ACCENT}; border: none; color: white; }}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#Primary:disabled {{ background: {PRIMARY_DISABLED_BG}; color: {PRIMARY_DISABLED_TEXT}; }}
QPushButton#Danger {{ background: transparent; border: 1px solid {DANGER}; color: {DANGER}; }}
QPushButton#Danger:hover {{ background: {DANGER}; color: white; }}
QPushButton#Link {{ background: transparent; border: none; color: {ACCENT}; padding: 4px; }}

QLineEdit, QComboBox, QPlainTextEdit, QSpinBox {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 7px 10px; selection-background-color: {ACCENT}; selection-color: #ffffff;
}}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; outline: none;
    selection-background-color: {ACCENT}; selection-color: #ffffff;
}}
QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 2px 8px; color: {TEXT}; }}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{ background: {ACCENT}; color: #ffffff; }}
QPlainTextEdit#Log {{
    font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace; font-size: 9pt;
    background: {LOG_BG};
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QListView::indicator, QListWidget::indicator {{
    width: 16px; height: 16px; border-radius: 5px; border: 1px solid {MUTED}; background: {SURFACE};
}}
QCheckBox::indicator:hover, QListView::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QListView::indicator:checked, QListWidget::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT}; image: url({CHECK});
}}
QCheckBox::indicator:disabled {{ border-color: {BORDER}; }}

QProgressBar {{
    background: {SURFACE_2}; border: none; border-radius: 6px; height: 12px; text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 6px; }}

QScrollArea {{ border: none; }}
QListView, QListWidget, QTreeWidget {{
    background: transparent; border: none;
}}
QListView#Library::item {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; margin: 6px; padding: 8px;
}}
QListView#Library::item:hover {{ border-color: {ACCENT}; }}
QListView#Library::item:selected {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; color: {TEXT}; }}
QListWidget#Checklist::item {{ padding: 6px 4px; border-bottom: 1px solid {BORDER}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {MUTED}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ height: 0; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}
QMessageBox, QDialog {{ background: {SURFACE}; }}
"""


apply("dark")
