"""Extraction des installateurs GOG avec innoextract --gog."""
from __future__ import annotations

import shutil
from pathlib import Path

from gogphysical.config import Settings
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
        raise ExtractError(
            "innoextract est introuvable. Installez-le (https://constexpr.org/innoextract/) "
            "ou indiquez son chemin dans les paramètres."
        )
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for i, setup in enumerate(installers, 1):
        rep.check()
        rep.log(f"Extraction {i}/{len(installers)} : {setup.name}")

        counter = {"n": 0}

        def on_line(line: str, label=setup.name) -> None:
            if line.startswith(" - "):
                counter["n"] += 1
                if counter["n"] % 50 == 0:
                    rep.progress(0, 0, f"{label} : {counter['n']} fichiers extraits")
            else:
                rep.log("  " + line)

        code = run(
            [exe, "--gog", "--progress=0", "--color=0", "--exclude-temp", "--output-dir", str(out_dir), str(setup)],
            rep, on_line=on_line,
        )
        rep.log(f"  {counter['n']} fichiers extraits")
        if code != 0:
            raise ExtractError(f"innoextract a échoué sur {setup.name} (code {code}).")
    if not any(out_dir.iterdir()):
        raise ExtractError("innoextract n'a produit aucun fichier.")
    return out_dir


def patches_in(folder: Path) -> list[Path]:
    """Les patch_*.exe d'un dossier (mises à jour GOG, optionnelles)."""
    return sorted((p for p in folder.glob("*.exe") if p.name.lower().startswith("patch_")), key=lambda p: p.name.lower())
