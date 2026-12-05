"""Bibliothèque GOG : grille de jaquettes avec recherche."""
from __future__ import annotations

from PySide6.QtCore import QSize, QSortFilterProxyModel, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap, QStandardItem, QStandardItemModel
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLineEdit, QListView, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from gogphysical.gog.api import GogApi, LibraryGame
from gogphysical.ui import theme
from gogphysical.ui.widgets import label
from gogphysical.ui.workers import run_task

GAME_ROLE = Qt.UserRole + 1
THUMB = QSize(196, 110)


def _placeholder() -> QPixmap:
    pm = QPixmap(THUMB)
    pm.fill(QColor(theme.SURFACE_2))
    return pm


def _icon(pm: QPixmap) -> QIcon:
    """Même image en mode normal et sélectionné (sinon Qt la teinte à la sélection)."""
    icon = QIcon()
    icon.addPixmap(pm, QIcon.Normal)
    icon.addPixmap(pm, QIcon.Selected)
    icon.addPixmap(pm, QIcon.Active)
    return icon


class LibraryPage(QWidget):
    game_selected = Signal(object)        # LibraryGame
    local_import = Signal(str)            # dossier d'installateurs locaux

    def __init__(self, api: GogApi, parent=None) -> None:
        super().__init__(parent)
        self.api = api
        self._tasks: list = []
        self._loaded = False
        self.net = QNetworkAccessManager(self)
        self.net.finished.connect(self._on_thumb)
        self._items_by_url: dict[str, list[QStandardItem]] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 16)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(label("Bibliothèque", "H1"))
        self.count = label("", "Badge")
        head.addWidget(self.count)
        head.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un jeu…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(280)
        head.addWidget(self.search)
        self.btn_refresh = QPushButton("Actualiser")
        self.btn_refresh.clicked.connect(self.refresh)
        head.addWidget(self.btn_refresh)
        btn_import = QPushButton("Importer des installateurs…")
        btn_import.setToolTip("Créer des ISO à partir d'installateurs GOG déjà téléchargés")
        btn_import.clicked.connect(self._import)
        head.addWidget(btn_import)
        lay.addLayout(head)
        self.status = label("", "Muted")
        lay.addWidget(self.status)

        self.model = QStandardItemModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.view = QListView()
        self.view.setObjectName("Library")
        self.view.setModel(self.proxy)
        self.view.setViewMode(QListView.IconMode)
        self.view.setResizeMode(QListView.Adjust)
        self.view.setMovement(QListView.Static)
        self.view.setUniformItemSizes(True)
        self.view.setIconSize(THUMB)
        self.view.setGridSize(QSize(THUMB.width() + 36, THUMB.height() + 74))
        self.view.setWordWrap(True)
        self.view.setSpacing(4)
        self.view.setEditTriggers(QListView.NoEditTriggers)
        self.view.activated.connect(self._open)
        self.view.clicked.connect(self._open)
        lay.addWidget(self.view, 1)

    def showEvent(self, e) -> None:  # chargement paresseux
        super().showEvent(e)
        if not self._loaded:
            self.refresh()

    def refresh(self) -> None:
        self._loaded = True
        self.btn_refresh.setEnabled(False)
        self.status.setText("Chargement de la bibliothèque…")
        run_task(self, lambda rep: self.api.library(), self._fill, self._error, self._tasks)

    def _error(self, msg: str) -> None:
        self.btn_refresh.setEnabled(True)
        self.status.setText("Impossible de charger la bibliothèque : " + msg)

    def _fill(self, games: list[LibraryGame]) -> None:
        self.btn_refresh.setEnabled(True)
        self.model.clear()
        self._items_by_url.clear()
        ph = _icon(_placeholder())
        win = 0
        for g in games:
            it = QStandardItem(ph, g.title)
            it.setData(g, GAME_ROLE)
            it.setToolTip(g.title + ("" if g.windows else "\n(pas d'installateur Windows)"))
            if not g.windows:
                it.setForeground(QColor(theme.MUTED))
            else:
                win += 1
            self.model.appendRow(it)
            if g.thumbnail_url:
                self._items_by_url.setdefault(g.thumbnail_url, []).append(it)
        self.count.setText(f"{len(games)} jeux")
        self.status.setText("" if games else "Aucun jeu dans la bibliothèque.")
        for url in self._items_by_url:
            self.net.get(QNetworkRequest(QUrl(url)))

    def _on_thumb(self, reply: QNetworkReply) -> None:
        url = reply.request().url().toString()
        data = reply.readAll()
        reply.deleteLater()
        pm = QPixmap()
        if reply.error() == QNetworkReply.NoError and pm.loadFromData(data):
            icon = _icon(pm.scaled(THUMB, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            for it in self._items_by_url.get(url, []):
                it.setIcon(icon)

    def _open(self, index) -> None:
        g = self.proxy.data(index, GAME_ROLE)
        if not g:
            return
        if not g.windows:
            QMessageBox.information(self, g.title, "Ce jeu n'a pas d'installateur Windows : impossible d'en faire un disque d'installation.")
            return
        self.game_selected.emit(g)

    def _import(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Dossier contenant setup_*.exe et les .bin")
        if folder:
            self.local_import.emit(folder)
