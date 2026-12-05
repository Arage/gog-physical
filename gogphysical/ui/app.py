"""Fenêtre principale."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QMainWindow, QMessageBox, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from gogphysical import APP_NAME, __version__
from gogphysical.config import Settings
from gogphysical.gog.api import GogApi
from gogphysical.gog.auth import GogSession
from gogphysical.ui import theme
from gogphysical.ui.game_page import GamePage
from gogphysical.ui.library_page import LibraryPage
from gogphysical.ui.login_page import LoginPage
from gogphysical.ui.settings_page import SettingsPage
from gogphysical.ui.widgets import label


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 820)
        self.setMinimumSize(1040, 680)
        self.settings = Settings.load()
        self.session = GogSession()
        self.api = GogApi(self.session)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 18, 14, 14)
        sv.setSpacing(4)
        logo = QHBoxLayout()
        logo.addWidget(label("GOG", "LogoAccent"))
        logo.addWidget(label("Physical", "Logo"))
        logo.addStretch(1)
        sv.addLayout(logo)
        self.nav_library = self._nav("Bibliothèque")
        self.nav_settings = self._nav("Paramètres")
        sv.addWidget(self.nav_library)
        sv.addWidget(self.nav_settings)
        sv.addStretch(1)
        self.account = label("", "Muted", wrap=True)
        sv.addWidget(self.account)
        self.btn_logout = QPushButton("Se déconnecter")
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

        self._update_account()
        self.show_page(self.library if self.session.logged_in else self.login)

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
        self.account.setText("Connecté à GOG" if self.session.logged_in else "Non connecté")

    def _after_login(self) -> None:
        self._update_account()
        self.library.refresh()
        self.show_page(self.library)

    def logout(self) -> None:
        if QMessageBox.question(self, "Déconnexion", "Se déconnecter du compte GOG ?") != QMessageBox.Yes:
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
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.QSS)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
