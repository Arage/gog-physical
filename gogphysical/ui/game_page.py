"""Page d'un jeu : choix des fichiers et du format, puis téléchargement -> ISO."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from gogphysical.config import Settings
from gogphysical.gog.api import LANG_TABLE, DownloadFile, GameDetails, GogApi, LibraryGame
from gogphysical.pipeline import extract as extractor
from gogphysical.pipeline.iss import COMPRESSIONS
from gogphysical.pipeline.media import MEDIA, estimate_disks
from gogphysical.pipeline.project import STEP_LABELS, STEPS, GameProject
from gogphysical.ui import theme
from gogphysical.ui.widgets import Card, human_size, label
from gogphysical.ui.workers import Task, run_task

ICONS = {"todo": "○", "run": "◉", "done": "✓", "fail": "✗"}
COLORS = {"todo": theme.MUTED, "run": theme.ACCENT, "done": theme.SUCCESS, "fail": theme.DANGER}


class GamePage(QWidget):
    back = Signal()
    step_changed = Signal(str, str)   # étape, état

    def __init__(self, api: GogApi, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.api = api
        self.settings = settings
        self.details: Optional[GameDetails] = None
        self.game: Optional[LibraryGame] = None
        self.local_dir: Optional[Path] = None
        self.project: Optional[GameProject] = None
        self.task: Optional[Task] = None
        self._tasks: list = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 20, 28, 20)
        outer.setSpacing(14)

        head = QHBoxLayout()
        b = QPushButton("←  Bibliothèque")
        b.setObjectName("Link")
        b.clicked.connect(self._back)
        head.addWidget(b)
        head.addStretch(1)
        outer.addLayout(head)
        title_row = QHBoxLayout()
        self.title = label("", "H1")
        title_row.addWidget(self.title)
        self.version = label("", "Badge")
        title_row.addWidget(self.version)
        title_row.addStretch(1)
        outer.addLayout(title_row)

        body = QHBoxLayout()
        body.setSpacing(16)
        outer.addLayout(body, 1)

        # ---- colonne options -------------------------------------------------
        opts = Card()
        opts.setFixedWidth(400)
        opts.body.addWidget(label("Contenu", "H2"))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        form.setVerticalSpacing(10)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Nom du jeu")
        form.addRow("Titre", self.title_edit)
        self.lang = QComboBox()
        self.lang.currentIndexChanged.connect(self._refresh_files)
        form.addRow("Langue", self.lang)
        opts.body.addLayout(form)
        opts.body.addWidget(label("Installateurs", "Muted"))
        self.files = QListWidget()
        self.files.setObjectName("Checklist")
        self.files.setMinimumHeight(110)
        opts.body.addWidget(self.files, 1)
        self.dlc_title = label("DLC", "Muted")
        opts.body.addWidget(self.dlc_title)
        self.dlcs = QListWidget()
        self.dlcs.setObjectName("Checklist")
        self.dlcs.setMinimumHeight(90)
        self.dlcs.itemChanged.connect(lambda _: self._update_estimate())
        opts.body.addWidget(self.dlcs, 1)

        opts.body.addWidget(label("Disque", "H2"))
        form2 = QFormLayout()
        form2.setVerticalSpacing(10)
        self.media = QComboBox()
        for m in MEDIA.values():
            self.media.addItem(m.label, m.key)
        self.media.setCurrentIndex(max(0, self.media.findData(settings.media)))
        self.media.currentIndexChanged.connect(self._update_estimate)
        form2.addRow("Format", self.media)
        self.compression = QComboBox()
        for k, v in COMPRESSIONS.items():
            self.compression.addItem(v, k)
        self.compression.setCurrentIndex(max(0, self.compression.findData(settings.compression)))
        form2.addRow("Compression", self.compression)
        opts.body.addLayout(form2)
        self.estimate = label("", "Muted", wrap=True)
        opts.body.addWidget(self.estimate)
        body.addWidget(opts)

        # ---- colonne création ------------------------------------------------
        run = Card()
        run.body.addWidget(label("Création des disques", "H2"))
        steps_row = QGridLayout()
        steps_row.setHorizontalSpacing(14)
        self.step_labels = {}
        for i, s in enumerate(STEPS):
            lab = label("")
            self.step_labels[s] = lab
            steps_row.addWidget(lab, 0, i)
        steps_row.setColumnStretch(len(STEPS), 1)
        run.body.addLayout(steps_row)
        self.progress_label = label("", "Muted")
        run.body.addWidget(self.progress_label)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        run.body.addWidget(self.bar)

        btns = QHBoxLayout()
        self.btn_all = QPushButton("Télécharger et créer les ISO")
        self.btn_all.setObjectName("Primary")
        self.btn_all.clicked.connect(lambda: self.start(download=True, repack=True))
        btns.addWidget(self.btn_all)
        self.btn_dl = QPushButton("Télécharger")
        self.btn_dl.clicked.connect(lambda: self.start(download=True, repack=False))
        btns.addWidget(self.btn_dl)
        self.btn_repack = QPushButton("Recréer les ISO")
        self.btn_repack.setToolTip("Refaire le script, la compilation et les ISO (après changement de format par exemple)")
        self.btn_repack.clicked.connect(lambda: self.start(download=False, repack=True))
        btns.addWidget(self.btn_repack)
        btns.addStretch(1)
        run.body.addLayout(btns)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_cancel = QPushButton("Annuler")
        self.btn_cancel.setObjectName("Danger")
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_cancel.hide()
        btns.addWidget(self.btn_cancel)
        self.btn_open = QPushButton("Ouvrir le dossier")
        self.btn_open.clicked.connect(self._open_folder)
        btns.addWidget(self.btn_open)
        run.body.addLayout(btns)

        self.log = QPlainTextEdit()
        self.log.setObjectName("Log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        run.body.addWidget(self.log, 1)
        body.addWidget(run, 1)

        self.step_changed.connect(self._set_step)
        self._reset_steps()

    # ------------------------------------------------------------------ chargement
    def load_game(self, game: LibraryGame) -> None:
        self._reset(game.title)
        self.game = game
        self.local_dir = None
        self.title_edit.setEnabled(False)
        self.lang.setEnabled(True)
        self.btn_all.setText("Télécharger et créer les ISO")
        self.btn_dl.show()
        self._set_busy(True, "Lecture des détails du jeu…")
        run_task(self, lambda rep: self.api.game_details(game.id), self._on_details, self._on_error, self._tasks)

    def load_local(self, folder: str) -> None:
        self.local_dir = Path(folder)
        self.game = None
        self.details = None
        try:
            self.project = GameProject.from_local(self.settings, self.local_dir)
        except FileNotFoundError as e:
            QMessageBox.warning(self, "Import", str(e))
            self.back.emit()
            return
        self._reset(self.project.state.title)
        self.title_edit.setEnabled(True)
        self.title_edit.setText(self.project.state.title)
        self.lang.setEnabled(False)
        self.dlc_title.hide()
        self.dlcs.hide()
        self.btn_dl.hide()
        self.btn_all.setText("Créer les ISO")
        for exe in extractor.installers_in(self.local_dir):
            bins = sorted(self.local_dir.glob(exe.stem + "*.bin"))
            size = exe.stat().st_size + sum(b.stat().st_size for b in bins)
            self.files.addItem(f"{exe.name}  +{len(bins)} .bin   ({human_size(size)})")
        self._local_size = sum(p.stat().st_size for p in self.local_dir.iterdir() if p.is_file())
        self._update_estimate()
        self._sync_steps()

    def _reset(self, title: str) -> None:
        self.title.setText(title)
        self.version.setText("")
        self.version.hide()
        self.title_edit.setText(title)
        self.lang.blockSignals(True)
        self.lang.clear()
        self.lang.blockSignals(False)
        self.files.clear()
        self.dlcs.clear()
        self.dlc_title.show()
        self.dlcs.show()
        self.log.clear()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.progress_label.setText("")
        self.estimate.setText("")
        self._reset_steps()

    def _on_details(self, details: GameDetails) -> None:
        self._set_busy(False)
        self.details = details
        self.title.setText(details.title)
        self.title_edit.setText(details.title)
        self.project = GameProject.open(self.settings, details.title, details.id)
        langs = details.languages
        if not langs:
            self.progress_label.setText("Aucun installateur Windows hors ligne pour ce jeu.")
            for b in (self.btn_all, self.btn_dl, self.btn_repack):
                b.setEnabled(False)
            return
        self.lang.blockSignals(True)
        for lang in langs:
            self.lang.addItem(lang, lang)
        wanted = LANG_TABLE.get(self.settings.language, "English")
        idx = self.lang.findData(wanted)
        if idx < 0:
            idx = self.lang.findData("English")
        self.lang.setCurrentIndex(max(0, idx))
        self.lang.blockSignals(False)
        self.dlcs.blockSignals(True)
        for d in details.dlcs:
            it = QListWidgetItem(d.title)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if self.settings.include_dlc else Qt.Unchecked)
            it.setData(Qt.UserRole, d)
            self.dlcs.addItem(it)
        self.dlcs.blockSignals(False)
        self.dlc_title.setText(f"DLC ({len(details.dlcs)})" if details.dlcs else "DLC : aucun")
        self._refresh_files()
        self._sync_steps()

    def _on_error(self, msg: str) -> None:
        self._set_busy(False)
        self.progress_label.setText("Erreur : " + msg)
        QMessageBox.warning(self, "Erreur", msg)

    # ------------------------------------------------------------------ sélection
    def _language(self) -> Optional[str]:
        return self.lang.currentData()

    def selected_files(self) -> list[DownloadFile]:
        if not self.details:
            return []
        lang = self._language()
        files = list(self.details.base.by_language.get(lang, []))
        for i in range(self.dlcs.count()):
            it = self.dlcs.item(i)
            if it.checkState() != Qt.Checked:
                continue
            d = it.data(Qt.UserRole)
            pick = d.by_language.get(lang) or d.by_language.get("English") or next(iter(d.by_language.values()), [])
            files += pick
        return files

    def _refresh_files(self) -> None:
        self.files.clear()
        if not self.details:
            return
        base = self.details.base.by_language.get(self._language(), [])
        for f in base:
            self.files.addItem(f"{f.description}   ({f.size_text})")
        if base:
            self.version.setText("v" + base[0].version if base[0].version else "")
            self.version.setVisible(bool(base[0].version))
        self._update_estimate()

    def _update_estimate(self) -> None:
        media = MEDIA[self.media.currentData()]
        if self.local_dir:
            total = getattr(self, "_local_size", 0)
        else:
            total = sum(f.size for f in self.selected_files())
        if total:
            n = estimate_disks(total, media)
            self.estimate.setText(
                f"Taille des installateurs : {human_size(total)} — environ {n} disque{'s' if n > 1 else ''} "
                f"{media.label} (le nombre exact dépend de la compression)."
            )
        else:
            self.estimate.setText("")

    # ------------------------------------------------------------------ étapes
    def _reset_steps(self) -> None:
        for s in STEPS:
            self._set_step(s, "todo")

    def _sync_steps(self) -> None:
        self._reset_steps()
        if self.project:
            for s in self.project.state.done:
                self._set_step(s, "done")
            self.btn_repack.setEnabled(self.project.is_done("download"))

    def _set_step(self, step: str, state: str) -> None:
        lab = self.step_labels[step]
        lab.setText(f"{ICONS[state]} {STEP_LABELS[step]}")
        lab.setStyleSheet(f"color: {COLORS[state]}; font-weight: 600;")

    # ------------------------------------------------------------------ exécution
    def start(self, download: bool, repack: bool) -> None:
        if not self.project or (self.task and self.task.isRunning()):
            return
        media_key = self.media.currentData()
        compression = self.compression.currentData()
        self.settings.media = media_key
        self.settings.compression = compression
        self.settings.save()
        if self.local_dir:
            new_title = self.title_edit.text().strip() or self.project.state.title
            if new_title != self.project.state.title:
                self.project = GameProject.from_local(self.settings, self.local_dir, new_title)
                self.title.setText(new_title)
            download = False
        files = self.selected_files() if download else []
        if download and not files:
            QMessageBox.information(self, "Téléchargement", "Aucun installateur sélectionné.")
            return
        if not download and not self.project.is_done("download"):
            QMessageBox.information(self, "ISO", "Téléchargez d'abord le jeu.")
            return
        proj = self.project
        api = self.api
        emit = self.step_changed.emit

        def job(rep):
            current = {"step": None}

            def step(name):
                if current["step"]:
                    emit(current["step"], "done")
                current["step"] = name
                emit(name, "run")

            try:
                if download:
                    step("download")
                    proj.download(api, files, rep)
                images = None
                if repack:
                    if download or not proj.is_done("extract"):
                        step("extract")
                        proj.extract(rep)
                    step("iss")
                    proj.generate_iss(rep, media_key, compression)
                    step("compile")
                    proj.compile(rep)
                    step("iso")
                    images = proj.make_isos(rep)
                if current["step"]:
                    emit(current["step"], "done")
                return images
            except Exception:
                if current["step"]:
                    emit(current["step"], "fail")
                raise

        self._reset_steps()
        if not download and repack:
            for s in ("download",):
                self._set_step(s, "done")
            if proj.is_done("extract"):
                self._set_step("extract", "done")
        self.task = Task(job, self)
        self.task.log.connect(self._append_log)
        self.task.progress.connect(self._on_progress)
        self.task.succeeded.connect(self._on_done)
        self.task.failed.connect(self._on_failed)
        self.task.cancelled.connect(self._on_cancelled)
        self._set_busy(True, "En cours…")
        self.task.start()

    def cancel(self) -> None:
        if self.task and self.task.isRunning():
            self.task.cancel()
            self.progress_label.setText("Annulation…")

    def _append_log(self, text: str) -> None:
        self.log.appendPlainText(text)

    def _on_progress(self, done: int, total: int, text: str) -> None:
        if total <= 0:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
        if text:
            self.progress_label.setText(text)

    def _on_done(self, images) -> None:
        self._set_busy(False)
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        if images:
            too_big = [i for i in images if not i.fits]
            msg = f"{len(images)} image(s) ISO créée(s) dans {images[0].path.parent}"
            self.progress_label.setText("Terminé — " + msg)
            self._append_log("\n✓ " + msg)
            if too_big:
                QMessageBox.warning(self, "Capacité", "Certaines images dépassent la capacité du disque choisi : essayez un format plus grand.")
        else:
            self.progress_label.setText("Téléchargement terminé et vérifié.")
        self._sync_steps()

    def _on_failed(self, msg: str) -> None:
        self._set_busy(False)
        self.bar.setRange(0, 1000)
        self.progress_label.setText("Échec : " + msg)
        QMessageBox.warning(self, "Échec", msg)

    def _on_cancelled(self) -> None:
        self._set_busy(False)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.progress_label.setText("Annulé. Le téléchargement reprendra là où il s'est arrêté.")
        self._sync_steps()

    def _set_busy(self, busy: bool, text: str = "") -> None:
        for w in (self.btn_all, self.btn_dl, self.btn_repack, self.lang, self.dlcs, self.media, self.compression, self.title_edit):
            w.setEnabled(not busy)
        if not busy and self.game:
            self.title_edit.setEnabled(False)
        if not busy and self.local_dir:
            self.lang.setEnabled(False)
        if not busy and self.project:
            self.btn_repack.setEnabled(self.project.is_done("download"))
        self.btn_cancel.setVisible(busy and self.task is not None and self.task.isRunning())
        if busy:
            self.bar.setRange(0, 0)
        if text:
            self.progress_label.setText(text)
        if busy is False and self.task is None:
            self.bar.setRange(0, 1000)

    def _open_folder(self) -> None:
        if not self.project:
            return
        folder = self.project.iso_dir if self.project.iso_dir.exists() else self.project.folder
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _back(self) -> None:
        if self.task and self.task.isRunning():
            if QMessageBox.question(self, "Tâche en cours", "Une tâche est en cours. L'annuler ?") != QMessageBox.Yes:
                return
            self.task.cancel()
            self.task.wait(5000)
        self.task = None
        self.back.emit()
