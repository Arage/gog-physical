"""Détection et exécution des outils externes : innoextract et ISCC (Inno Setup)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional, Sequence

from gogphysical.config import Settings
from gogphysical.pipeline.reporting import Cancelled, Reporter

IS_WINDOWS = sys.platform == "win32"


def _candidates_iscc() -> list[Path]:
    roots = []
    for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        v = os.environ.get(var)
        if v:
            roots.append(Path(v))
    roots += [Path(r"C:\Program Files (x86)"), Path(r"C:\Program Files")]
    if not IS_WINDOWS:
        wine_c = Path.home() / ".wine" / "drive_c"
        roots += [wine_c / "Program Files (x86)", wine_c / "Program Files"]
    out = []
    for r in roots:
        for name in ("Inno Setup 6", "Programs/Inno Setup 6", "Inno Setup 7"):
            out.append(r / name / "ISCC.exe")
    return out


def find_innoextract(settings: Settings) -> Optional[str]:
    if settings.innoextract_path and Path(settings.innoextract_path).exists():
        return settings.innoextract_path
    found = shutil.which("innoextract")
    if found:
        return found
    local = Path(__file__).resolve().parent.parent / "tools" / ("innoextract.exe" if IS_WINDOWS else "innoextract")
    return str(local) if local.exists() else None


def find_iscc(settings: Settings) -> Optional[str]:
    if settings.iscc_path and Path(settings.iscc_path).exists():
        return settings.iscc_path
    found = shutil.which("ISCC") or shutil.which("iscc")
    if found:
        return found
    for c in _candidates_iscc():
        if c.exists():
            return str(c)
    return None


def find_wine(settings: Settings) -> Optional[str]:
    if IS_WINDOWS:
        return None
    if settings.wine_path and Path(settings.wine_path).exists():
        return settings.wine_path
    return shutil.which("wine")


def iscc_command(settings: Settings) -> Optional[list[str]]:
    iscc = find_iscc(settings)
    if not iscc:
        return None
    if IS_WINDOWS or not iscc.lower().endswith(".exe"):
        return [iscc]
    wine = find_wine(settings)
    return [wine, iscc] if wine else None


def to_iscc_path(path: Path, settings: Settings) -> str:
    """Chemin lisible par ISCC (sous Wine, Z: pointe sur la racine Unix)."""
    p = str(Path(path).resolve())
    if IS_WINDOWS:
        return p
    iscc = find_iscc(settings) or ""
    if iscc.lower().endswith(".exe"):
        return "Z:" + p.replace("/", "\\")
    return p


def run(cmd: Sequence[str], rep: Reporter, on_line: Optional[Callable[[str], None]] = None, cwd: Optional[Path] = None) -> int:
    """Lance une commande, relaie sa sortie ligne par ligne et gère l'annulation."""
    rep.log("$ " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    flags = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0
    proc = subprocess.Popen(
        list(cmd), cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=flags,
    )
    assert proc.stdout
    try:
        for raw in proc.stdout:
            if rep.cancelled:
                proc.kill()
                raise Cancelled()
            line = raw.rstrip("\r\n")
            if not line:
                continue
            if on_line:
                on_line(line)
            else:
                rep.log(line)
    finally:
        proc.stdout.close()
    return proc.wait()
