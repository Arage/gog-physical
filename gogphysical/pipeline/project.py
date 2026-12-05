"""Orchestration des étapes pour un jeu : téléchargement -> extraction -> .iss -> ISCC -> ISO."""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from gogphysical.config import Settings
from gogphysical.gog.api import DownloadFile, GogApi
from gogphysical.gog.downloader import Downloader, load_manifest, save_manifest
from gogphysical.pipeline import compiler, extract as extractor, gameinfo, iso as isomaker
from gogphysical.pipeline.iss import IssOptions, write_iss
from gogphysical.pipeline.media import MEDIA, estimate_disks, slice_layout
from gogphysical.pipeline.reporting import Reporter
from gogphysical.tools import to_iscc_path

STEPS = ("download", "extract", "iss", "compile", "iso")
STEP_LABELS = {
    "download": "Téléchargement",
    "extract": "Extraction",
    "iss": "Script Inno Setup",
    "compile": "Compilation",
    "iso": "Images ISO",
}


def slugify(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", isomaker.ascii_name(text)).strip("_").lower()
    return s or "game"


def guess_title(filename: str) -> str:
    """setup_the_witcher_3_wild_hunt_4.04_(12345).exe -> The Witcher 3 Wild Hunt"""
    stem = re.sub(r"^setup_", "", Path(filename).stem, flags=re.I)
    stem = re.split(r"_(?=\d+(?:\.\d+)+|\(|v\d|\d{4,})", stem)[0]
    return stem.replace("_", " ").strip().title() or "Jeu"


def guess_version(filename: str) -> str:
    m = re.search(r"_v?(\d+(?:\.\d+)+[a-z0-9.]*)", Path(filename).stem, re.I)
    return m.group(1) if m else ""


@dataclass
class ProjectState:
    title: str
    gog_id: Optional[int] = None
    version: str = ""
    done: list[str] = field(default_factory=list)
    media: str = "dvd5"
    compression: str = "lzma2/fast"
    isos: list[str] = field(default_factory=list)


class GameProject:
    def __init__(self, folder: Path, state: ProjectState, settings: Settings) -> None:
        self.folder = folder
        self.state = state
        self.settings = settings
        folder.mkdir(parents=True, exist_ok=True)

    # -- chemins -----------------------------------------------------------
    downloads = property(lambda self: self.folder / "installers")
    extracted = property(lambda self: self.folder / "extracted")
    build = property(lambda self: self.folder / "build")
    output = property(lambda self: self.folder / "build" / "output")
    iso_dir = property(lambda self: self.folder / "iso")
    script = property(lambda self: self.folder / "build" / "setup.iss")
    manifest = property(lambda self: self.folder / "manifest.json")

    @classmethod
    def open(cls, settings: Settings, title: str, gog_id: Optional[int] = None) -> "GameProject":
        folder = settings.work_path / (f"{slugify(title)}_{gog_id}" if gog_id else slugify(title))
        state_file = folder / "project.json"
        state = ProjectState(title=title, gog_id=gog_id, media=settings.media, compression=settings.compression)
        if state_file.exists():
            try:
                data = json.loads(state_file.read_text(encoding="utf-8"))
                state = ProjectState(**{**asdict(state), **data})
            except (ValueError, TypeError):
                pass
        return cls(folder, state, settings)

    @classmethod
    def from_local(cls, settings: Settings, installers_dir: Path, title: Optional[str] = None) -> "GameProject":
        """Projet à partir d'installateurs déjà présents sur le disque (CLI / import)."""
        exes = extractor.installers_in(installers_dir)
        if not exes:
            raise FileNotFoundError(f"Aucun setup_*.exe dans {installers_dir}")
        title = title or guess_title(exes[0].name)
        proj = cls.open(settings, title)
        proj._local_installers = installers_dir
        if "download" not in proj.state.done:
            proj.state.done.append("download")
        return proj

    def save(self) -> None:
        (self.folder / "project.json").write_text(json.dumps(asdict(self.state), indent=2, ensure_ascii=False), encoding="utf-8")

    def _mark(self, step: str) -> None:
        idx = STEPS.index(step)
        self.state.done = [s for s in STEPS[: idx + 1]]
        self.save()

    def is_done(self, step: str) -> bool:
        return step in self.state.done

    @property
    def installers_dir(self) -> Path:
        return getattr(self, "_local_installers", None) or self.downloads

    # -- étapes -------------------------------------------------------------
    def download(self, api: GogApi, files: list[DownloadFile], rep: Reporter) -> None:
        if files:
            self.state.version = files[0].version or self.state.version
        save_manifest(self.manifest, files)
        Downloader(api, rep).download_all(files, self.downloads)
        save_manifest(self.manifest, files)
        self._mark("download")

    def extract(self, rep: Reporter) -> None:
        exes = extractor.installers_in(self.installers_dir)
        if not exes:
            raise FileNotFoundError("Aucun installateur setup_*.exe téléchargé.")
        if not self.state.version:
            self.state.version = guess_version(exes[0].name)
        extractor.extract(exes, self.extracted, self.settings, rep)
        self._mark("extract")

    def analyse(self) -> gameinfo.ExtractedGame:
        return gameinfo.analyse(self.extracted, self.state.title, self.state.gog_id)

    def generate_iss(self, rep: Reporter, media_key: Optional[str] = None, compression: Optional[str] = None) -> Path:
        self.state.media = media_key or self.state.media
        self.state.compression = compression or self.state.compression
        media = MEDIA[self.state.media]
        game = self.analyse()
        layout = slice_layout(media, allow_large_slices=media.key == "bd100")
        if game.ignored_roots:
            rep.log("Dossiers ignorés : " + ", ".join(game.ignored_roots))
        rep.log(
            f"Contenu : {game.total_size / 1e9:.2f} Go — estimation sans compression : "
            f"{estimate_disks(game.total_size, media)} disque(s) {media.label}"
        )
        rep.log(f"Découpage : {layout.slices_per_disk} tranche(s) de {layout.slice_size / 1e9:.3f} Go par disque")
        if layout.needs_inno_652:
            rep.log("⚠ Ce format demande Inno Setup 6.5.2 ou plus récent (tranches de plus de 2,1 Go).")
        if game.primary:
            rep.log(f"Exécutable principal : {game.primary.path}")
        else:
            rep.log("⚠ Aucun exécutable de jeu détecté : pas de raccourci créé.")
        for r in game.redists:
            rep.log(f"Composant détecté : {r.label} ({r.inno_path})")
        opts = IssOptions(
            title=self.state.title,
            version=self.state.version,
            gog_id=self.state.gog_id or (int(game.gog_id) if game.gog_id and game.gog_id.isdigit() else None),
            layout=layout,
            output_dir=self.output,
            compression=self.state.compression,
            install_dir_root=self.settings.install_dir_root,
            path_mapper=lambda p: to_iscc_path(Path(p), self.settings),
        )
        write_iss(game, opts, self.script)
        rep.log(f"Script écrit : {self.script}")
        self._mark("iss")
        return self.script

    def compile(self, rep: Reporter) -> None:
        compiler.compile_iss(self.script, self.output, self.settings, rep)
        disks = compiler.group_by_disk(self.output)
        rep.log(f"Compilation terminée : {len(disks)} disque(s)")
        self._mark("compile")

    def make_isos(self, rep: Reporter) -> list[isomaker.DiscImage]:
        media = MEDIA[self.state.media]
        disks = compiler.group_by_disk(self.output)
        if self.iso_dir.exists():
            for old in self.iso_dir.glob("*.iso"):
                old.unlink()
        icon = None
        try:
            icon = self.analyse().icon
        except Exception:
            pass
        images = isomaker.build_isos(disks, self.output / "setup.exe", self.iso_dir, self.state.title, media, rep, icon)
        self.state.isos = [str(i.path) for i in images]
        self._mark("iso")
        if not self.settings.keep_intermediate:
            rep.log("Suppression des fichiers intermédiaires (extraction et compilation)")
            shutil.rmtree(self.extracted, ignore_errors=True)
            shutil.rmtree(self.output, ignore_errors=True)
        return images

    def repack(self, rep: Reporter, media_key: Optional[str] = None, compression: Optional[str] = None) -> list[isomaker.DiscImage]:
        """Toutes les étapes locales (après téléchargement)."""
        if not self.is_done("extract"):
            self.extract(rep)
        self.generate_iss(rep, media_key, compression)
        self.compile(rep)
        return self.make_isos(rep)
