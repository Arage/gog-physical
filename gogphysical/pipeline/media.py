"""Formats de disque et calcul du découpage Inno Setup (DiskSliceSize / SlicesPerDisk)."""
from __future__ import annotations

import math
from dataclasses import dataclass

SECTOR = 2048
# Inno Setup < 6.5.2 limite une tranche à 2 100 000 000 octets.
LEGACY_MAX_SLICE = 2_100_000_000
# Un fichier ISO 9660 ne peut pas dépasser 4 Gio - 1 (sans multi-extent).
ISO_MAX_FILE = (4 << 30) - SECTOR
MAX_SLICES_PER_DISK = 26
# Place laissée sur chaque disque pour le système de fichiers ISO/Joliet/UDF.
FS_OVERHEAD = 12 * (1 << 20)
# Place réservée sur le disque 1 pour setup.exe, autorun.inf, icône.
FIRST_DISK_RESERVE = 48 * (1 << 20)


@dataclass(frozen=True)
class Media:
    key: str
    label: str
    capacity: int  # octets utilisables d'après la norme

    @property
    def usable(self) -> int:
        return self.capacity - FS_OVERHEAD


MEDIA = {
    m.key: m
    for m in (
        Media("cd700", "CD 700 Mo", 737_280_000),
        Media("dvd5", "DVD-5 (4,7 Go)", 4_700_372_992),
        Media("dvd9", "DVD-9 double couche (8,5 Go)", 8_543_666_176),
        Media("bd25", "Blu-ray BD-25 (25 Go)", 25_025_314_816),
        Media("bd50", "Blu-ray BD-50 (50 Go)", 50_050_629_632),
        Media("bd100", "Blu-ray BDXL (100 Go)", 100_103_356_416),
    )
}


@dataclass(frozen=True)
class SliceLayout:
    slices_per_disk: int
    slice_size: int
    reserve_bytes: int
    needs_inno_652: bool  # tranches > 2,1 Go : Inno Setup 6.5.2 ou plus récent requis

    def iss_lines(self) -> list[str]:
        return [
            "DiskSpanning=yes",
            f"SlicesPerDisk={self.slices_per_disk}",
            f"DiskSliceSize={self.slice_size}",
            f"DiskClusterSize={SECTOR}",
            f"ReserveBytes={self.reserve_bytes}",
        ]


def slice_layout(media: Media, allow_large_slices: bool = False) -> SliceLayout:
    """Choisit le nombre de tranches par disque et leur taille.

    Par défaut, on reste sous 2,1 Go par tranche (compatible avec toutes les
    versions d'Inno Setup 6). Pour le BDXL, 26 tranches ne suffisent pas : on
    passe alors à des tranches plus grosses (Inno Setup >= 6.5.2).
    """
    usable = media.usable
    max_slice = ISO_MAX_FILE if allow_large_slices else LEGACY_MAX_SLICE
    slices = max(1, math.ceil(usable / max_slice))
    if slices > MAX_SLICES_PER_DISK:
        slices = MAX_SLICES_PER_DISK
    size = (usable // slices) // SECTOR * SECTOR
    if size > ISO_MAX_FILE:
        size = ISO_MAX_FILE
    return SliceLayout(
        slices_per_disk=slices,
        slice_size=size,
        reserve_bytes=FIRST_DISK_RESERVE,
        needs_inno_652=size > LEGACY_MAX_SLICE,
    )


def media_label(media: Media) -> str:
    """Libellé traduit du format (repli sur le libellé français intégré)."""
    from gogphysical.i18n import tr
    text = tr("media." + media.key)
    return media.label if text == "media." + media.key else text


def estimate_disks(payload_bytes: int, media: Media) -> int:
    """Estimation (sans compression) du nombre de disques nécessaires."""
    return max(1, math.ceil((payload_bytes + FIRST_DISK_RESERVE) / media.usable))
