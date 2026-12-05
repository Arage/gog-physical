"""Paramètres : dossiers, outils externes, préférences."""
from __future__ import annotations

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from gogphysical.config import Settings
from gogphysical.gog.api import LANG_TABLE
from gogphysical.tools import IS_WINDOWS, find_innoextract, find_iscc, find_wine
from gogphysical.ui import theme
from gogphysical.ui.widgets import Card, label


class PathField(QWidget):
    def __init__(self, value: str, placeholder: str, directory: bool = False, filt: str = "") -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.edit.setPlaceholderText(placeholder)
        lay.addWidget(self.edit, 1)
        b = QPushButton("Parcourir…")
        lay.addWidget(b)
        self._dir, self._filt = directory, filt
        b.clicked.connect(self._browse)

    def _browse(self) -> None:
        if self._dir:
            p = QFileDialog.getExistingDirectory(self, "Choisir un dossier", self.edit.text())
        else:
            p, _ = QFileDialog.getOpenFileName(self, "Choisir un fichier", self.edit.text(), self._filt)
        if p:
            self.edit.setText(p)

    def text(self) -> str:
        return self.edit.text().strip()


class SettingsPage(QWidget):
    saved = Signal()

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 16)
        outer.addWidget(label("Paramètres", "H1"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setSpacing(16)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        s = settings
        c1 = Card()
        c1.body.addWidget(label("Dossiers et préférences", "H2"))
        f1 = QFormLayout()
        f1.setVerticalSpacing(10)
        self.work = PathField(s.work_dir, "Dossier de travail", directory=True)
        f1.addRow("Dossier de travail", self.work)
        self.lang = QComboBox()
        for code, name in LANG_TABLE.items():
            self.lang.addItem(f"{name} ({code})", code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(s.language)))
        f1.addRow("Langue préférée", self.lang)
        self.install_root = QLineEdit(s.install_dir_root)
        self.install_root.setToolTip("Dossier d'installation proposé par l'installateur des disques. Constantes Inno acceptées ({sd}, {autopf}…).")
        f1.addRow("Installer les jeux dans", self.install_root)
        self.dlc = QCheckBox("Cocher les DLC par défaut")
        self.dlc.setChecked(s.include_dlc)
        f1.addRow("", self.dlc)
        self.keep = QCheckBox("Conserver les fichiers intermédiaires (extraction, compilation)")
        self.keep.setChecked(s.keep_intermediate)
        f1.addRow("", self.keep)
        c1.body.addLayout(f1)
        lay.addWidget(c1)

        c2 = Card()
        c2.body.addWidget(label("Outils externes", "H2"))
        c2.body.addWidget(label(
            "innoextract extrait les installateurs GOG ; Inno Setup (ISCC.exe) compile le nouvel "
            "installateur multi-disque. Laissez vide pour la détection automatique.",
            "Muted", wrap=True,
        ))
        f2 = QFormLayout()
        f2.setVerticalSpacing(10)
        exe = "Exécutables (*.exe)" if IS_WINDOWS else ""
        self.inno = PathField(s.innoextract_path, "Détection automatique", filt=exe)
        f2.addRow("innoextract", self.inno)
        self.iscc = PathField(s.iscc_path, "Détection automatique", filt="ISCC.exe (ISCC.exe)")
        f2.addRow("ISCC.exe", self.iscc)
        self.wine = PathField(s.wine_path, "Détection automatique")
        if not IS_WINDOWS:
            f2.addRow("Wine", self.wine)
        c2.body.addLayout(f2)
        self.status = label("", wrap=True)
        c2.body.addWidget(self.status)
        links = QHBoxLayout()
        for text, url in (
            ("Télécharger innoextract", "https://constexpr.org/innoextract/"),
            ("Télécharger Inno Setup 6", "https://jrsoftware.org/isdl.php"),
        ):
            b = QPushButton(text)
            b.setObjectName("Link")
            b.clicked.connect(lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
            links.addWidget(b)
        links.addStretch(1)
        c2.body.addLayout(links)
        lay.addWidget(c2)
        lay.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        b = QPushButton("Enregistrer")
        b.setObjectName("Primary")
        b.clicked.connect(self.save)
        row.addWidget(b)
        outer.addLayout(row)
        self.refresh_status()

    def refresh_status(self) -> None:
        def line(name: str, path) -> str:
            if path:
                return f"<span style='color:{theme.SUCCESS}'>✓</span> {name} : {path}"
            return f"<span style='color:{theme.DANGER}'>✗</span> {name} : introuvable"

        parts = [line("innoextract", find_innoextract(self.settings)), line("ISCC", find_iscc(self.settings))]
        if not IS_WINDOWS:
            parts.append(line("Wine", find_wine(self.settings)))
        self.status.setText("<br>".join(parts))

    def save(self) -> None:
        s = self.settings
        s.work_dir = self.work.text() or s.work_dir
        s.language = self.lang.currentData()
        s.install_dir_root = self.install_root.text() or r"{sd}\GOG Games"
        s.include_dlc = self.dlc.isChecked()
        s.keep_intermediate = self.keep.isChecked()
        s.innoextract_path = self.inno.text()
        s.iscc_path = self.iscc.text()
        s.wine_path = self.wine.text()
        s.save()
        self.refresh_status()
        self.saved.emit()
