"""Écran de connexion GOG.

La connexion se fait sur la page officielle de GOG, affichée dans une vue web
intégrée (Qt WebEngine). Si WebEngine n'est pas disponible, on ouvre le
navigateur et l'utilisateur colle l'adresse finale.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from gogphysical.assets import asset
from gogphysical.gog.auth import GogSession, extract_code, is_success_url, login_url
from gogphysical.ui.widgets import Card, center, label
from gogphysical.ui.workers import run_task

try:  # Qt WebEngine est optionnel
    from PySide6.QtWebEngineCore import QWebEngineProfile
    from PySide6.QtWebEngineWidgets import QWebEngineView

    HAS_WEBENGINE = True
except Exception:  # pragma: no cover - dépend de l'installation
    HAS_WEBENGINE = False


class WebLoginDialog(QDialog):
    code_received = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Connexion à GOG")
        self.resize(520, 720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        # Profil hors disque : aucun cookie GOG n'est conservé par l'application.
        self.profile = QWebEngineProfile(self)
        self.view = QWebEngineView(self)
        from PySide6.QtWebEngineCore import QWebEnginePage
        self.view.setPage(QWebEnginePage(self.profile, self.view))
        self.view.urlChanged.connect(self._on_url)
        lay.addWidget(self.view)
        self.view.load(QUrl(login_url()))

    def _on_url(self, url: QUrl) -> None:
        text = url.toString()
        if is_success_url(text):
            code = extract_code(text)
            if code:
                self.code_received.emit(code)
                self.accept()


class LoginPage(QWidget):
    logged_in = Signal()

    def __init__(self, session: GogSession, parent=None) -> None:
        super().__init__(parent)
        self.session = session
        self._tasks: list = []

        card = Card(margins=32, spacing=14)
        card.setFixedWidth(520)
        logo = QLabel()
        logo.setAlignment(Qt.AlignCenter)
        logo.setPixmap(QIcon(asset("logo_transparent.png")).pixmap(QSize(220, 176)))
        card.body.addWidget(logo)
        card.body.addSpacing(4)
        card.body.addWidget(label("Connexion à GOG", "H1"))
        card.body.addWidget(label(
            "Connectez-vous avec votre compte GOG pour afficher votre bibliothèque. "
            "La connexion se fait sur la page officielle de GOG : l'application ne voit "
            "jamais votre mot de passe, elle reçoit seulement un jeton d'accès.",
            "Muted", wrap=True,
        ))
        self.btn_login = QPushButton("Se connecter avec GOG")
        self.btn_login.setObjectName("Primary")
        self.btn_login.setMinimumHeight(42)
        self.btn_login.clicked.connect(self.start_login)
        card.body.addWidget(self.btn_login)

        card.body.addSpacing(8)
        card.body.addWidget(label("Ou via votre navigateur", "H2"))
        card.body.addWidget(label(
            "1. Ouvrez la page de connexion.  2. Une fois connecté, copiez l'adresse de la page "
            "(elle contient « on_login_success » et « code= ») et collez-la ici.",
            "Muted", wrap=True,
        ))
        row = QHBoxLayout()
        b = QPushButton("Ouvrir dans le navigateur")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(login_url())))
        row.addWidget(b)
        row.addStretch(1)
        card.body.addLayout(row)
        row2 = QHBoxLayout()
        self.paste = QLineEdit()
        self.paste.setPlaceholderText("https://embed.gog.com/on_login_success?origin=client&code=…")
        row2.addWidget(self.paste, 1)
        self.btn_paste = QPushButton("Valider")
        self.btn_paste.clicked.connect(self._from_paste)
        row2.addWidget(self.btn_paste)
        card.body.addLayout(row2)
        self.status = label("", "Muted", wrap=True)
        card.body.addWidget(self.status)

        lay = QVBoxLayout(self)
        lay.addWidget(center(card))

    def start_login(self) -> None:
        if not HAS_WEBENGINE:
            QDesktopServices.openUrl(QUrl(login_url()))
            self.status.setText("Qt WebEngine indisponible : la page s'est ouverte dans votre navigateur. Collez l'adresse finale ci-dessous.")
            return
        dlg = WebLoginDialog(self)
        dlg.code_received.connect(self._exchange)
        dlg.exec()

    def _from_paste(self) -> None:
        code = extract_code(self.paste.text())
        if not code:
            self.status.setText("Aucun code trouvé dans cette adresse.")
            return
        self._exchange(code)

    def _exchange(self, code: str) -> None:
        self.status.setText("Connexion en cours…")
        self.btn_login.setEnabled(False)
        self.btn_paste.setEnabled(False)

        def done(_):
            self.status.setText("")
            self.paste.clear()
            self.btn_login.setEnabled(True)
            self.btn_paste.setEnabled(True)
            self.logged_in.emit()

        def fail(msg):
            self.btn_login.setEnabled(True)
            self.btn_paste.setEnabled(True)
            self.status.setText("")
            QMessageBox.warning(self, "Connexion impossible", msg)

        run_task(self, lambda rep: self.session.login_with_code(code), done, fail, self._tasks)
