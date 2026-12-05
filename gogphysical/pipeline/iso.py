"""Création d'une image ISO par disque (ISO 9660 + Joliet + UDF) avec pycdlib."""
from __future__ import annotations

import re
import shutil
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pycdlib

from gogphysical.pipeline.media import Media
from gogphysical.pipeline.reporting import Reporter


class IsoError(Exception):
    pass


@dataclass
class DiscImage:
    number: int
    path: Path
    size: int
    fits: bool


def ascii_name(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def volume_label(title: str, number: int, count: int, limit: int = 16) -> str:
    """Étiquette de volume : A-Z, 0-9 et _ ; 16 caractères max (limite Joliet)."""
    base = re.sub(r"[^A-Z0-9]+", "_", ascii_name(title).upper()).strip("_") or "GAME"
    suffix = f"_D{number}" if count > 1 else ""
    return base[: limit - len(suffix)].rstrip("_") + suffix


def iso9660_name(name: str) -> str:
    stem, dot, ext = name.upper().rpartition(".")
    if not dot:
        stem, ext = ext, ""
    stem = re.sub(r"[^A-Z0-9_]", "_", stem)[:27]
    ext = re.sub(r"[^A-Z0-9_]", "_", ext)[:3]
    return f"/{stem}.{ext};1" if ext else f"/{stem}.;1"


def _autorun(title: str, has_icon: bool) -> str:
    lines = ["[autorun]", "open=setup.exe", f"icon={'autorun.ico' if has_icon else 'setup.exe,0'}", f"label={ascii_name(title)[:32]}", "action=Installer " + ascii_name(title)]
    return "\r\n".join(lines) + "\r\n"


def _readme(title: str, number: int, count: int) -> str:
    return (
        f"{title}\r\nDisque {number} sur {count}\r\n\r\n"
        "Insérez le disque 1 et lancez setup.exe. L'installation vous demandera\r\n"
        "d'insérer les disques suivants au moment voulu : il suffit de changer de\r\n"
        "disque dans le même lecteur puis de cliquer sur OK.\r\n\r\n"
        f"Disc {number} of {count}. Insert disc 1 and run setup.exe; you will be\r\n"
        "prompted for the next discs during installation.\r\n"
    )


def build_isos(
    disks: dict[int, list[Path]],
    setup_exe: Path,
    out_dir: Path,
    title: str,
    media: Media,
    rep: Reporter,
    icon: Optional[Path] = None,
) -> list[DiscImage]:
    out_dir.mkdir(parents=True, exist_ok=True)
    staging = out_dir / "_extra"
    staging.mkdir(exist_ok=True)
    count = len(disks)
    images: list[DiscImage] = []
    safe_title = re.sub(r'[<>:"/\\|?*]+', "_", title).strip() or "game"
    for number, slices in disks.items():
        rep.check()
        files: list[tuple[Path, str]] = []
        if number == 1:
            files.append((setup_exe, "setup.exe"))
            if icon and icon.exists():
                files.append((icon, "autorun.ico"))
            autorun = staging / "autorun.inf"
            autorun.write_text(_autorun(title, bool(icon and icon.exists())), encoding="ascii", errors="ignore")
            files.append((autorun, "autorun.inf"))
        readme = staging / f"LISEZMOI_{number}.txt"
        readme.write_text(_readme(title, number, count), encoding="utf-8-sig")
        files.append((readme, "LISEZMOI.txt"))
        files += [(p, p.name) for p in slices]

        label = volume_label(title, number, count)
        target = out_dir / (f"{safe_title} - Disque {number} sur {count}.iso" if count > 1 else f"{safe_title}.iso")
        rep.log(f"Image {number}/{count} : {target.name} (volume {label})")
        iso = pycdlib.PyCdlib()
        iso.new(
            interchange_level=3,
            vol_ident=label,
            app_ident_str="GOG PHYSICAL",
            joliet=3,
            udf="2.60",
        )
        try:
            used = set()
            for src, name in files:
                iname = iso9660_name(name)
                n = 1
                while iname in used:
                    iname = iso9660_name(f"F{n}_{name}")
                    n += 1
                used.add(iname)
                iso.add_file(str(src), iso_path=iname, joliet_path="/" + name, udf_path="/" + name)

            def cb(done: int, total: int, _opaque=None) -> None:
                rep.check()
                rep.progress(done, total, f"Écriture ISO disque {number}/{count}")

            iso.write(str(target), progress_cb=cb)
        finally:
            iso.close()
        size = target.stat().st_size
        fits = size <= media.capacity
        if not fits:
            rep.log(f"  ⚠ {target.name} fait {size / 1e9:.2f} Go, plus que la capacité {media.label}.")
        images.append(DiscImage(number, target, size, fits))
    shutil.rmtree(staging, ignore_errors=True)
    return images
