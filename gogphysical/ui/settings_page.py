"""Paramètres : dossiers, outils externes, préférences."""
from __future__ import annotations

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from gogphysical import i18n
from gogphysical.config import Settings
from gogphysical.i18n import tr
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
        b = QPushButton(tr("settings.browse"))
        lay.addWidget(b)
        self._dir, self._filt = directory, filt
        b.clicked.connect(self._browse)

    def _browse(self) -> None:
        if self._dir:
            p = QFileDialog.getExistingDirectory(self, tr("settings.choose_folder"), self.edit.text())
        else:
            p, _ = QFileDialog.getOpenFileName(self, tr("settings.choose_file"), self.edit.text(), self._filt)
        if p:
            self.edit.setText(p)

    def text(self) -> str:
        return self.edit.text().strip()


class SettingsPage(QWidget):
    saved = Signal()
    ui_language_changed = Signal(str)
    ui_theme_changed = Signal(str)

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 16)
        outer.addWidget(label(tr("nav.settings"), "H1"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setSpacing(16)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        s = settings
        c1 = Card()
        c1.body.addWidget(label(tr("settings.prefs"), "H2"))
        f1 = QFormLayout()
        f1.setVerticalSpacing(10)
        self.ui_lang = QComboBox()
        self.ui_lang.addItem(tr("settings.ui_language_auto"), "auto")
        for code, name in i18n.available().items():
            self.ui_lang.addItem(name, code)
        self.ui_lang.setCurrentIndex(max(0, self.ui_lang.findData(s.ui_language or "auto")))
        f1.addRow(tr("settings.ui_language"), self.ui_lang)
        self.ui_theme = QComboBox()
        for key in theme.THEMES:
            self.ui_theme.addItem(tr("settings.theme_" + key), key)
        self.ui_theme.setCurrentIndex(max(0, self.ui_theme.findData(s.ui_theme or "dark")))
        f1.addRow(tr("settings.theme"), self.ui_theme)
        self.work = PathField(s.work_dir, tr("settings.work_dir"), directory=True)
        f1.addRow(tr("settings.work_dir"), self.work)
        self.lang = QComboBox()
        for code, name in LANG_TABLE.items():
            self.lang.addItem(f"{name} ({code})", code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(s.language)))
        f1.addRow(tr("settings.game_language"), self.lang)
        self.install_root = QLineEdit(s.install_dir_root)
        self.install_root.setToolTip(tr("settings.install_root_tip"))
        f1.addRow(tr("settings.install_root"), self.install_root)
        self.dlc = QCheckBox(tr("settings.dlc_default"))
        self.dlc.setChecked(s.include_dlc)
        f1.addRow("", self.dlc)
        self.keep = QCheckBox(tr("settings.keep"))
        self.keep.setChecked(s.keep_intermediate)
        f1.addRow("", self.keep)
        c1.body.addLayout(f1)
        lay.addWidget(c1)

        c2 = Card()
        c2.body.addWidget(label(tr("settings.tools"), "H2"))
        c2.body.addWidget(label(
            tr("settings.tools_intro"),
            "Muted", wrap=True,
        ))
        f2 = QFormLayout()
        f2.setVerticalSpacing(10)
        exe = tr("settings.exe_filter") if IS_WINDOWS else ""
        self.inno = PathField(s.innoextract_path, tr("settings.auto_detect"), filt=exe)
        f2.addRow("innoextract", self.inno)
        self.iscc = PathField(s.iscc_path, tr("settings.auto_detect"), filt="ISCC.exe (ISCC.exe)")
        f2.addRow("ISCC.exe", self.iscc)
        self.wine = PathField(s.wine_path, tr("settings.auto_detect"))
        if not IS_WINDOWS:
            f2.addRow("Wine", self.wine)
        c2.body.addLayout(f2)
        self.status = label("", wrap=True)
        c2.body.addWidget(self.status)
        links = QHBoxLayout()
        for text, url in (
            (tr("settings.get_innoextract"), "https://constexpr.org/innoextract/"),
            (tr("settings.get_inno"), "https://jrsoftware.org/isdl.php"),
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
        b = QPushButton(tr("settings.save"))
        b.setObjectName("Primary")
        b.clicked.connect(self.save)
        row.addWidget(b)
        outer.addLayout(row)
        self.refresh_status()

    def refresh_status(self) -> None:
        def line(name: str, path) -> str:
            if path:
                return f"<span style='color:{theme.SUCCESS}'>✓</span> " + tr("settings.tool_found", name=name, path=path)
            return f"<span style='color:{theme.DANGER}'>✗</span> " + tr("settings.tool_missing", name=name)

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
        new_lang = self.ui_lang.currentData()
        lang_changed = new_lang != (s.ui_language or "auto")
        s.ui_language = new_lang
        new_theme = self.ui_theme.currentData()
        theme_changed = new_theme != (s.ui_theme or "dark")
        s.ui_theme = new_theme
        s.save()
        self.refresh_status()
        self.saved.emit()
        if lang_changed or theme_changed:
            self.ui_language_changed.emit(new_lang)
