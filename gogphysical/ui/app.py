"""Fenêtre principale."""
from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QMainWindow, QMessageBox, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from gogphysical import APP_NAME, __version__
from gogphysical.assets import asset
from gogphysical import i18n
from gogphysical.i18n import tr
from gogphysical.config import Settings
from gogphysical.gog.api import GogApi
from gogphysical.gog.auth import GogSession
from gogphysical.ui import theme
from gogphysical.ui.game_page import GamePage
from gogphysical.ui.library_page import LibraryPage
from gogphysical.ui.login_page import LoginPage
from gogphysical.ui.settings_page import SettingsPage
from gogphysical.ui.titlebar import EdgeResizer, TitleBar
from gogphysical.ui.widgets import label


def apply_theme(app: QApplication, name: str) -> None:
    """Active le thème (palette Qt + feuille de style)."""
    theme.apply(name)
    pal = QPalette()
    for role, key in (
        (QPalette.Window, "BG"), (QPalette.Base, "SURFACE_2"), (QPalette.AlternateBase, "SURFACE"),
        (QPalette.Button, "SURFACE_2"), (QPalette.WindowText, "TEXT"), (QPalette.Text, "TEXT"),
        (QPalette.ButtonText, "TEXT"), (QPalette.ToolTipBase, "SURFACE_2"), (QPalette.ToolTipText, "TEXT"),
        (QPalette.PlaceholderText, "MUTED"), (QPalette.Highlight, "ACCENT_SOFT"),
        # Texte sélectionné lisible (sinon Fusion le met en noir ou blanc selon le système)
        (QPalette.HighlightedText, "TEXT"), (QPalette.Link, "ACCENT"),
    ):
        pal.setColor(role, QColor(getattr(theme, key)))
    app.setPalette(pal)
    app.setStyleSheet(theme.QSS)


_WINDOWS: list = []  # garde une référence sur la fenêtre principale active


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        # Fenêtre sans cadre Windows : barre de titre et boutons intégrés à l'app.
        # MinMaxButtons + SystemMenu gardent la réduction depuis la barre des tâches.
        self.setWindowFlags(
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint | Qt.WindowSystemMenuHint
        )
        self.resize(1280, 820)
        self.setMinimumSize(1040, 680)
        self.settings = Settings.load()
        self.session = GogSession()
        self.api = GogApi(self.session)

        frame = QWidget()
        frame.setObjectName("Frame")
        frame.setAttribute(Qt.WA_StyledBackground, True)
        self.setCentralWidget(frame)
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        self.titlebar = TitleBar(self)
        outer.addWidget(self.titlebar)
        root = QWidget()
        root.setObjectName("Root")
        outer.addWidget(root, 1)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.resizer = EdgeResizer(self)

        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 18, 14, 14)
        sv.setSpacing(4)
        sv.addSpacing(6)
        self.nav_library = self._nav(tr("nav.library"))
        self.nav_settings = self._nav(tr("nav.settings"))
        sv.addWidget(self.nav_library)
        sv.addWidget(self.nav_settings)
        sv.addStretch(1)
        self.account = label("", "Muted", wrap=True)
        sv.addWidget(self.account)
        self.btn_logout = QPushButton(tr("nav.logout"))
        self.btn_logout.setObjectName("NavButton")
        self.btn_logout.clicked.connect(self.logout)
        sv.addWidget(self.btn_logout)
        sv.addWidget(label(f"v{__version__}", "Muted"))
        h.addWidget(side)

        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.login = LoginPage(self.session)
        self.library = LibraryPage(self.api)
        self.game = GamePage(self.api, self.settings)
        self.settings_page = SettingsPage(self.settings)
        for w in (self.login, self.library, self.game, self.settings_page):
            self.stack.addWidget(w)

        self.login.logged_in.connect(self._after_login)
        self.library.game_selected.connect(self.open_game)
        self.library.local_import.connect(self.open_local)
        self.game.back.connect(lambda: self.show_page(self.library if self.session.logged_in else self.login))
        self.nav_library.clicked.connect(lambda: self.show_page(self.library if self.session.logged_in else self.login))
        self.nav_settings.clicked.connect(lambda: self.show_page(self.settings_page))
        self.settings_page.ui_language_changed.connect(self._change_language)

        self._update_account()
        self.show_page(self.library if self.session.logged_in else self.login)

    def _change_language(self, code: str) -> None:
        """Recrée la fenêtre avec la langue et le thème choisis (sauf si une tâche tourne)."""
        task = self.game.task
        if task is not None and task.isRunning():
            QMessageBox.information(self, tr("nav.settings"), tr("settings.language_later"))
            return
        i18n.set_language(code)
        apply_theme(QApplication.instance(), self.settings.ui_theme)
        new = MainWindow()
        new.setGeometry(self.geometry())
        new.show_page(new.settings_page)
        if self.isMaximized():
            new.showMaximized()
        else:
            new.show()
        _WINDOWS.append(new)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.close()
        if self in _WINDOWS:
            _WINDOWS.remove(self)

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.WindowStateChange:
            maximized = self.isMaximized()
            self.titlebar.sync_state()
            # Pas de liseré quand la fenêtre est agrandie
            m = 0 if maximized else 1
            self.centralWidget().layout().setContentsMargins(m, m, m, m)
        super().changeEvent(event)

    def _nav(self, text: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("NavButton")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        return b

    def show_page(self, page: QWidget) -> None:
        self.stack.setCurrentWidget(page)
        self.nav_library.setChecked(page in (self.library, self.login, self.game))
        self.nav_settings.setChecked(page is self.settings_page)

    def _update_account(self) -> None:
        self.btn_logout.setVisible(self.session.logged_in)
        self.account.setText(tr("nav.connected") if self.session.logged_in else tr("nav.disconnected"))

    def _after_login(self) -> None:
        self._update_account()
        self.library.refresh()
        self.show_page(self.library)

    def logout(self) -> None:
        if QMessageBox.question(self, tr("nav.logout_title"), tr("nav.logout_confirm")) != QMessageBox.Yes:
            return
        self.session.logout()
        self._update_account()
        self.show_page(self.login)

    def open_game(self, game) -> None:
        self.game.load_game(game)
        self.show_page(self.game)

    def open_local(self, folder: str) -> None:
        self.show_page(self.game)
        self.game.load_local(folder)


def main() -> int:
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    if sys.platform == "win32":
        # Identifiant propre : la barre des tâches affiche notre icône et non celle de Python.
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GOGPhysical.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(asset("icon.ico" if sys.platform == "win32" else "icon.png")))
    app.setStyle("Fusion")
    settings = Settings.load()
    apply_theme(app, settings.ui_theme)
    i18n.set_language(settings.ui_language)
    win = MainWindow()
    _WINDOWS.append(win)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
