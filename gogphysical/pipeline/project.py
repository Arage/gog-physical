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
from gogphysical.pipeline.iss import IssOptions, build_dlc_iss, build_iss, write_text
from gogphysical.pipeline.media import MEDIA, estimate_disks, slice_layout
from gogphysical.pipeline.reporting import Reporter
from gogphysical.tools import to_iscc_path

EXTRACT_LAYOUT = 2  # version de l'organisation du dossier extracted/

STEPS = ("download", "extract", "iss", "compile", "iso")
STEP_LABELS = {
    "download": "Téléchargement",
    "extract": "Extraction",
    "iss": "Script Inno",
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
    setups: list[str] = field(default_factory=list)    # setup_*.exe retenus ([] = tous)
    patches: list[str] = field(default_factory=list)   # patch_*.exe à graver
    extract_layout: int = 0


@dataclass
class Part:
    """Un installateur extrait : le jeu de base ou un DLC."""
    setup: str
    dir: str            # relatif à extracted/
    kind: str           # "base" ou "dlc"
    title: str
    gog_id: Optional[str] = None


class GameProject:
    def __init__(self, folder: Path, state: ProjectState, settings: Settings) -> None:
        self.folder = folder
        self.state = state
        self.settings = settings
        self._local_installers: Optional[Path] = None
        folder.mkdir(parents=True, exist_ok=True)

    # -- chemins -----------------------------------------------------------
    downloads = property(lambda self: self.folder / "installers")
    extracted = property(lambda self: self.folder / "extracted")
    build = property(lambda self: self.folder / "build")
    iso_dir = property(lambda self: self.folder / "iso")
    manifest = property(lambda self: self.folder / "manifest.json")
    parts_file = property(lambda self: self.folder / "extracted" / "parts.json")

    def script(self, kind: str) -> Path:
        return self.build / kind / "setup.iss"

    def output(self, kind: str) -> Path:
        return self.build / kind / "output"

    @classmethod
    def open(cls, settings: Settings, title: str, gog_id: Optional[int] = None) -> "GameProject":
        folder = settings.work_path / (f"{slugify(title)}_{gog_id}" if gog_id else slugify(title))
        state_file = folder / "project.json"
        state = ProjectState(title=title, gog_id=gog_id, media=settings.media, compression=settings.compression)
        if state_file.exists():
            try:
                data = json.loads(state_file.read_text(encoding="utf-8"))
                known = set(asdict(state))
                state = ProjectState(**{**asdict(state), **{k: v for k, v in data.items() if k in known}})
            except (ValueError, TypeError):
                pass
        proj = cls(folder, state, settings)
        if proj.is_done("extract") and state.extract_layout != EXTRACT_LAYOUT:
            # Ancienne organisation : il faut ré-extraire.
            state.done = [s for s in state.done if s == "download"]
        return proj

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
            proj.state.done.insert(0, "download")
        return proj

    def save(self) -> None:
        (self.folder / "project.json").write_text(json.dumps(asdict(self.state), indent=2, ensure_ascii=False), encoding="utf-8")

    def _mark(self, step: str) -> None:
        idx = STEPS.index(step)
        self.state.done = list(STEPS[: idx + 1])
        self.save()

    def is_done(self, step: str) -> bool:
        return step in self.state.done

    @property
    def installers_dir(self) -> Path:
        return self._local_installers or self.downloads

    # -- sélection -----------------------------------------------------------
    def select(self, setups: Optional[list[str]] = None, patches: Optional[list[str]] = None) -> None:
        """Fixe les installateurs et patchs retenus ; invalide l'extraction si la liste change."""
        if setups is not None:
            new = sorted(setups)
            if new != sorted(self.state.setups) and self.is_done("extract"):
                self.state.done = ["download"]
            self.state.setups = new
        if patches is not None:
            self.state.patches = sorted(patches)
        self.save()

    def selected_setups(self) -> list[Path]:
        exes = extractor.installers_in(self.installers_dir)
        if self.state.setups:
            wanted = {n.lower() for n in self.state.setups}
            exes = [e for e in exes if e.name.lower() in wanted]
        return exes

    def selected_patches(self) -> list[Path]:
        out = []
        for name in self.state.patches:
            p = self.installers_dir / name
            if p.exists():
                out.append(p)
        return out

    # -- étapes -------------------------------------------------------------
    def download(self, api: GogApi, files: list[DownloadFile], rep: Reporter) -> None:
        base = [f for f in files if not f.is_dlc and not f.is_patch]
        if base:
            self.state.version = base[0].version or self.state.version
        save_manifest(self.manifest, files)
        Downloader(api, rep).download_all(files, self.downloads)
        save_manifest(self.manifest, files)
        setups = [f.filename for f in files if f.filename.lower().startswith("setup_") and f.filename.lower().endswith(".exe")]
        patches = [f.filename for f in files if f.is_patch and f.filename]
        self.select(setups, patches)
        if not self.is_done("download"):
            self._mark("download")

    def _manifest_dlc_names(self) -> dict[str, tuple[bool, str]]:
        """nom de fichier setup -> (est un DLC, titre) d'après le manifeste."""
        return {f.filename.lower(): (f.is_dlc, f.product_title) for f in load_manifest(self.manifest) if f.filename}

    def extract(self, rep: Reporter) -> None:
        exes = self.selected_setups()
        if not exes:
            raise FileNotFoundError("Aucun installateur setup_*.exe téléchargé.")
        if not self.state.version:
            self.state.version = guess_version(exes[0].name)
        if self.extracted.exists():
            shutil.rmtree(self.extracted)
        self.extracted.mkdir(parents=True)
        manifest = self._manifest_dlc_names()
        parts: list[Part] = []
        for i, exe in enumerate(exes, 1):
            rep.check()
            rel = f"part{i:02d}"
            out = self.extracted / rel
            extractor.extract([exe], out, self.settings, rep)
            info = gameinfo.read_info(out)
            gid = str(info.get("gameId", "")) if info else ""
            root_id = str(info.get("rootGameId", "") or gid) if info else ""
            in_manifest = manifest.get(exe.name.lower())
            if self.state.gog_id and gid:
                is_dlc = gid != str(self.state.gog_id)
            elif info and root_id and gid:
                is_dlc = root_id != gid
            elif in_manifest:
                is_dlc = in_manifest[0]
            else:
                is_dlc = bool(parts)  # par défaut : le premier est le jeu de base
            title = (info or {}).get("name") or (in_manifest[1] if in_manifest else guess_title(exe.name))
            parts.append(Part(exe.name, rel, "dlc" if is_dlc else "base", title, gid or None))
            rep.log(f"  → {'DLC' if is_dlc else 'jeu de base'} : {title}")
        bases = [p for p in parts if p.kind == "base"]
        if not bases:
            parts[0].kind = "base"
            bases = [parts[0]]
        if len(bases) > 1:
            # Plusieurs installateurs « de base » (ex. jeu découpé en plusieurs setup) : on garde le premier.
            for p in bases[1:]:
                p.kind = "dlc"
        if not self.state.gog_id and bases[0].gog_id and bases[0].gog_id.isdigit():
            self.state.gog_id = int(bases[0].gog_id)
        self.parts_file.write_text(json.dumps([asdict(p) for p in parts], indent=2, ensure_ascii=False), encoding="utf-8")
        self.state.extract_layout = EXTRACT_LAYOUT
        self._mark("extract")

    def parts(self) -> list[Part]:
        return [Part(**d) for d in json.loads(self.parts_file.read_text(encoding="utf-8"))]

    def analyse(self) -> gameinfo.ExtractedGame:
        base = next(p for p in self.parts() if p.kind == "base")
        return gameinfo.analyse(self.extracted / base.dir, self.state.title, self.state.gog_id)

    def analyse_dlcs(self) -> list[tuple[str, gameinfo.ExtractedGame]]:
        out = []
        for p in self.parts():
            if p.kind == "dlc":
                out.append((p.title, gameinfo.analyse(self.extracted / p.dir, p.title, int(p.gog_id) if p.gog_id and p.gog_id.isdigit() else None)))
        return out

    def _opts(self, layout, kind: str) -> IssOptions:
        return IssOptions(
            title=self.state.title,
            version=self.state.version,
            gog_id=self.state.gog_id,
            layout=layout,
            output_dir=self.output(kind),
            compression=self.state.compression,
            install_dir_root=self.settings.install_dir_root,
            path_mapper=lambda p: to_iscc_path(Path(p), self.settings),
        )

    def generate_iss(self, rep: Reporter, media_key: Optional[str] = None, compression: Optional[str] = None) -> list[Path]:
        self.state.media = media_key or self.state.media
        self.state.compression = compression or self.state.compression
        media = MEDIA[self.state.media]
        layout = slice_layout(media, allow_large_slices=media.key == "bd100")
        game = self.analyse()
        dlcs = self.analyse_dlcs()
        rep.log(f"Découpage : {layout.slices_per_disk} tranche(s) de {layout.slice_size / 1e9:.3f} Go par disque")
        if layout.needs_inno_652:
            rep.log("⚠ Ce format demande Inno Setup 6.5.2 ou plus récent (tranches de plus de 2,1 Go).")
        rep.log(
            f"Jeu de base : {game.total_size / 1e9:.2f} Go — estimation sans compression : "
            f"{estimate_disks(game.total_size, media)} disque(s) {media.label}"
        )
        if game.primary:
            rep.log(f"Exécutable principal : {game.primary.path}")
        else:
            rep.log("⚠ Aucun exécutable de jeu détecté : pas de raccourci créé.")
        for r in game.redists:
            rep.log(f"Composant détecté : {r.label} ({r.inno_path})")
        shutil.rmtree(self.build, ignore_errors=True)
        scripts = [write_text(build_iss(game, self._opts(layout, "base")), self.script("base"))]
        if dlcs:
            size = sum(g.total_size for _, g in dlcs)
            rep.log(f"DLC ({len(dlcs)}) : {size / 1e9:.2f} Go sur des disques séparés — " + ", ".join(t for t, _ in dlcs))
            scripts.append(write_text(build_dlc_iss(dlcs, self._opts(layout, "dlc")), self.script("dlc")))
        for sc in scripts:
            rep.log(f"Script écrit : {sc}")
        self._mark("iss")
        return scripts

    def kinds(self) -> list[str]:
        return [k for k in ("base", "dlc") if self.script(k).exists()]

    def compile(self, rep: Reporter) -> None:
        for kind in self.kinds():
            rep.log(f"Compilation : {'jeu de base' if kind == 'base' else 'DLC'}")
            compiler.compile_iss(self.script(kind), self.output(kind), self.settings, rep)
            disks = compiler.group_by_disk(self.output(kind))
            rep.log(f"  {len(disks)} disque(s)")
        self._mark("compile")

    def make_isos(self, rep: Reporter) -> list[isomaker.DiscImage]:
        media = MEDIA[self.state.media]
        if self.iso_dir.exists():
            for old in self.iso_dir.glob("*.iso"):
                old.unlink()
        icon = None
        try:
            icon = self.analyse().icon
        except Exception:
            pass
        patches = self.selected_patches()
        images: list[isomaker.DiscImage] = []
        base_disks = compiler.group_by_disk(self.output("base"))
        base_setup = self.output("base") / "setup.exe"
        extras = None
        if patches:
            need = sum(p.stat().st_size for p in patches)
            if need <= isomaker.free_space_last_disc(base_disks, base_setup, media):
                extras = [(p, f"{isomaker.PATCH_DIR}/{p.name}") for p in patches]
                rep.log(f"{len(patches)} patch(s) ajouté(s) au dernier disque du jeu, dossier {isomaker.PATCH_DIR}")
        images += isomaker.build_isos(base_disks, base_setup, self.iso_dir, self.state.title, media, rep, icon,
                                      last_disc_extras=extras)
        if "dlc" in self.kinds():
            dlc_disks = compiler.group_by_disk(self.output("dlc"))
            images += isomaker.build_isos(
                dlc_disks, self.output("dlc") / "setup.exe", self.iso_dir, self.state.title, media, rep, icon,
                set_name="DLC", tag="DLC",
                note="Ces disques installent les DLC. Installez d'abord le jeu de base : le dossier du jeu sera retrouvé automatiquement.",
            )
        if patches and extras is None:
            images.append(isomaker.build_patch_iso(patches, self.iso_dir, self.state.title, media, rep))
        self.state.isos = [str(i.path) for i in images]
        self._mark("iso")
        if not self.settings.keep_intermediate:
            rep.log("Suppression des fichiers intermédiaires (extraction et compilation)")
            shutil.rmtree(self.extracted, ignore_errors=True)
            shutil.rmtree(self.build, ignore_errors=True)
        return images

    def repack(self, rep: Reporter, media_key: Optional[str] = None, compression: Optional[str] = None) -> list[isomaker.DiscImage]:
        """Toutes les étapes locales (après téléchargement)."""
        if not self.is_done("extract"):
            self.extract(rep)
        self.generate_iss(rep, media_key, compression)
        self.compile(rep)
        return self.make_isos(rep)
