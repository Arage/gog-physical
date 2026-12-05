"""Création des images ISO (ISO 9660 + Joliet + UDF) avec pycdlib."""
from __future__ import annotations

import re
import shutil
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pycdlib

from gogphysical.i18n import tr
from gogphysical.pipeline.media import FS_OVERHEAD, Media, media_label
from gogphysical.pipeline.reporting import Reporter

PATCH_DIR = "Patchs"


class IsoError(Exception):
    pass


@dataclass
class DiscImage:
    number: int
    path: Path
    size: int
    fits: bool
    set_name: str = ""


def ascii_name(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def safe_filename(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "_", text).strip() or "game"


def volume_label(title: str, number: int, count: int, limit: int = 16, tag: str = "") -> str:
    """Étiquette de volume : A-Z, 0-9 et _ ; 16 caractères max (limite Joliet)."""
    base = re.sub(r"[^A-Z0-9]+", "_", ascii_name(title).upper()).strip("_") or "GAME"
    suffix = (f"_{tag}" if tag else "") + (f"_D{number}" if count > 1 else "")
    return base[: limit - len(suffix)].rstrip("_") + suffix


def iso9660_name(name: str) -> str:
    stem, dot, ext = name.upper().rpartition(".")
    if not dot:
        stem, ext = ext, ""
    stem = re.sub(r"[^A-Z0-9_]", "_", stem)[:27]
    ext = re.sub(r"[^A-Z0-9_]", "_", ext)[:3]
    return f"{stem}.{ext};1" if ext else f"{stem}.;1"


def iso9660_dir(name: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "_", ascii_name(name).upper())[:31] or "DIR"


def _autorun(title: str, has_icon: bool) -> str:
    lines = ["[autorun]", "open=setup.exe", f"icon={'autorun.ico' if has_icon else 'setup.exe,0'}",
             f"label={ascii_name(title)[:32]}", "action=Installer " + ascii_name(title)]
    return "\r\n".join(lines) + "\r\n"


def _readme(title: str, number: int, count: int, note: str = "") -> str:
    text = (
        f"{title}\r\nDisque {number} sur {count}\r\n\r\n"
        "Insérez le disque 1 et lancez setup.exe. L'installation vous demandera\r\n"
        "d'insérer les disques suivants au moment voulu : il suffit de changer de\r\n"
        "disque dans le même lecteur puis de cliquer sur OK.\r\n"
    )
    if note:
        text += "\r\n" + note + "\r\n"
    text += (
        f"\r\nDisc {number} of {count}. Insert disc 1 and run setup.exe; you will be\r\n"
        "prompted for the next discs during installation.\r\n"
    )
    return text


def _patch_readme(title: str) -> str:
    return (
        f"{title} - patchs GOG\r\n\r\n"
        "Ces patchs mettent à jour une installation existante d'une version à la\r\n"
        "suivante. Ils ne sont pas nécessaires après une installation depuis ces\r\n"
        "disques, qui contiennent déjà la dernière version.\r\n\r\n"
        "These patches update an existing installation from one version to the next.\r\n"
        "They are not needed after installing from these discs, which already contain\r\n"
        "the latest version.\r\n"
    )


def write_iso(entries: list[tuple[Path, str]], target: Path, label: str, rep: Reporter, progress_label: str) -> int:
    """Écrit une ISO ; ``entries`` = (fichier source, chemin dans l'ISO avec '/')."""
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=3, vol_ident=label, app_ident_str="GOG PHYSICAL", joliet=3, udf="2.60")
    try:
        dirs: dict[str, str] = {"": ""}
        used: set[str] = set()
        for src, rel in entries:
            parts = rel.split("/")
            # Création des dossiers intermédiaires
            for i in range(1, len(parts)):
                key = "/".join(parts[:i])
                if key not in dirs:
                    iso_dir = dirs["/".join(parts[: i - 1])] + "/" + iso9660_dir(parts[i - 1])
                    dirs[key] = iso_dir
                    iso.add_directory(iso_dir, joliet_path="/" + key, udf_path="/" + key)
            parent = dirs["/".join(parts[:-1])]
            iname = parent + "/" + iso9660_name(parts[-1])
            n = 1
            while iname.upper() in used:
                iname = parent + "/" + iso9660_name(f"F{n}_{parts[-1]}")
                n += 1
            used.add(iname.upper())
            iso.add_file(str(src), iso_path=iname, joliet_path="/" + rel, udf_path="/" + rel)

        def cb(done: int, total: int, _opaque=None) -> None:
            rep.check()
            rep.progress(done, total, progress_label)

        iso.write(str(target), progress_cb=cb)
    finally:
        iso.close()
    return target.stat().st_size


def estimated_size(entries: list[tuple[Path, str]]) -> int:
    return sum(p.stat().st_size for p, _ in entries) + 2 * (1 << 20)


def build_isos(
    disks: dict[int, list[Path]],
    setup_exe: Path,
    out_dir: Path,
    title: str,
    media: Media,
    rep: Reporter,
    icon: Optional[Path] = None,
    set_name: str = "",
    note: str = "",
    last_disc_extras: Optional[list[tuple[Path, str]]] = None,
    tag: str = "",
) -> list[DiscImage]:
    """Une ISO par disque d'un installateur Inno multi-disque.

    ``set_name`` complète le nom des fichiers (ex. « DLC ») ; ``last_disc_extras``
    ajoute des fichiers sur le dernier disque (ex. les patchs).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    staging = out_dir / "_extra"
    staging.mkdir(exist_ok=True)
    count = len(disks)
    full_title = f"{title} - {set_name}" if set_name else title
    base_name = safe_filename(full_title)
    images: list[DiscImage] = []
    try:
        for number, slices in disks.items():
            rep.check()
            entries: list[tuple[Path, str]] = []
            if number == 1:
                entries.append((setup_exe, "setup.exe"))
                has_icon = bool(icon and icon.exists())
                if has_icon:
                    entries.append((icon, "autorun.ico"))
                autorun = staging / f"autorun_{tag or 'base'}.inf"
                autorun.write_text(_autorun(full_title, has_icon), encoding="ascii", errors="ignore")
                entries.append((autorun, "autorun.inf"))
            readme = staging / f"LISEZMOI_{tag or 'base'}_{number}.txt"
            readme.write_text(_readme(full_title, number, count, note), encoding="utf-8-sig")
            entries.append((readme, "LISEZMOI.txt"))
            entries += [(p, p.name) for p in slices]
            if number == count and last_disc_extras:
                entries += last_disc_extras
                patch_readme = staging / "LISEZMOI_patchs.txt"
                patch_readme.write_text(_patch_readme(title), encoding="utf-8-sig")
                entries.append((patch_readme, f"{PATCH_DIR}/LISEZMOI.txt"))

            label = volume_label(title, number, count, tag=tag)
            target = out_dir / (f"{base_name} - Disque {number} sur {count}.iso" if count > 1 else f"{base_name}.iso")
            rep.log(tr("log.iso_image", i=number, n=count, name=target.name, label=label))
            size = write_iso(entries, target, label, rep, tr("log.iso_writing", set=set_name or tr("log.set_game"), i=number, n=count))
            fits = size <= media.capacity
            if not fits:
                rep.log("  ⚠ " + tr("log.iso_too_big", name=target.name, size=f"{size / 1e9:.2f}", media=media_label(media)))
            images.append(DiscImage(number, target, size, fits, set_name))
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return images


def build_patch_iso(patches: list[Path], out_dir: Path, title: str, media: Media, rep: Reporter) -> DiscImage:
    """ISO de données contenant uniquement les patchs (quand ils ne tiennent pas ailleurs)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    readme = out_dir / "_LISEZMOI_patchs.txt"
    readme.write_text(_patch_readme(title), encoding="utf-8-sig")
    entries = [(readme, "LISEZMOI.txt")] + [(p, f"{PATCH_DIR}/{p.name}") for p in patches]
    target = out_dir / f"{safe_filename(title)} - Patchs.iso"
    rep.log(tr("log.iso_patches", name=target.name))
    try:
        size = write_iso(entries, target, volume_label(title, 1, 1, tag="P"), rep, tr("log.iso_writing_patches"))
    finally:
        readme.unlink(missing_ok=True)
    fits = size <= media.capacity
    if not fits:
        rep.log("  ⚠ " + tr("log.iso_patches_too_big", name=target.name, media=media_label(media)))
    return DiscImage(1, target, size, fits, "Patchs")


def free_space_last_disc(disks: dict[int, list[Path]], setup_exe: Path, media: Media) -> int:
    last = max(disks)
    used = sum(p.stat().st_size for p in disks[last]) + (setup_exe.stat().st_size if last == 1 else 0)
    return media.capacity - FS_OVERHEAD - used - 4 * (1 << 20)
