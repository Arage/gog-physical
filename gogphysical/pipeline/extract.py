"""Extraction des installateurs GOG avec innoextract --gog."""
from __future__ import annotations

import shutil
from pathlib import Path

from gogphysical.config import Settings
from gogphysical.i18n import tr
from gogphysical.pipeline.reporting import Reporter
from gogphysical.tools import find_innoextract, run


class ExtractError(Exception):
    pass


def installers_in(folder: Path) -> list[Path]:
    """Les setup_*.exe d'un dossier (jeu de base d'abord, DLC ensuite)."""
    exes = sorted(p for p in folder.glob("*.exe") if p.name.lower().startswith("setup_"))
    exes.sort(key=lambda p: ("dlc" in p.name.lower(), p.name.lower()))
    return exes


def extract(installers: list[Path], out_dir: Path, settings: Settings, rep: Reporter) -> Path:
    """Extrait chaque installateur dans ``out_dir`` (le jeu, puis chaque DLC par-dessus).

    innoextract retrouve tout seul les fichiers .bin associés s'ils sont dans le
    même dossier que le setup_*.exe. ``--gog`` gère les archives RAR / Galaxy
    contenues dans ces .bin.
    """
    exe = find_innoextract(settings)
    if not exe:
        raise ExtractError(tr("err.innoextract_missing"))
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for i, setup in enumerate(installers, 1):
        rep.check()
        rep.log(tr("log.extracting", i=i, n=len(installers), name=setup.name))

        counter = {"n": 0}

        def on_line(line: str, label=setup.name) -> None:
            if line.startswith(" - "):
                counter["n"] += 1
                if counter["n"] % 50 == 0:
                    rep.progress(0, 0, tr("log.extracted_progress", name=label, n=counter["n"]))
            else:
                rep.log("  " + line)

        code = run(
            [exe, "--gog", "--progress=0", "--color=0", "--exclude-temp", "--output-dir", str(out_dir), str(setup)],
            rep, on_line=on_line,
        )
        rep.log("  " + tr("log.extracted", n=counter["n"]))
        if code != 0:
            raise ExtractError(tr("err.innoextract_failed", name=setup.name, code=code))
    if not any(out_dir.iterdir()):
        raise ExtractError(tr("err.innoextract_empty"))
    return out_dir


def patches_in(folder: Path) -> list[Path]:
    """Les patch_*.exe d'un dossier (mises à jour GOG, optionnelles)."""
    return sorted((p for p in folder.glob("*.exe") if p.name.lower().startswith("patch_")), key=lambda p: p.name.lower())
