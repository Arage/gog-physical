"""Compilation du .iss avec ISCC et regroupement des tranches par disque."""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from gogphysical.config import Settings
from gogphysical.i18n import tr
from gogphysical.pipeline.iss import OUTPUT_BASENAME
from gogphysical.pipeline.reporting import Reporter
from gogphysical.tools import IS_WINDOWS, iscc_command, run, to_iscc_path


class CompileError(Exception):
    pass


_SLICE = re.compile(rf"^{OUTPUT_BASENAME}-(\d+)([a-z]?)\.bin$", re.I)


def compile_iss(script: Path, output_dir: Path, settings: Settings, rep: Reporter) -> Path:
    cmd = iscc_command(settings)
    if not cmd:
        hint = tr("err.iscc_hint_windows") if IS_WINDOWS else tr("err.iscc_hint_wine")
        raise CompileError(tr("err.iscc_missing", hint=hint))
    output_dir.mkdir(parents=True, exist_ok=True)
    for old in list(output_dir.glob(f"{OUTPUT_BASENAME}*.bin")) + list(output_dir.glob(f"{OUTPUT_BASENAME}.exe")):
        old.unlink()

    def on_line(line: str) -> None:
        low = line.lower()
        if low.startswith("compressing:"):
            rep.progress(0, 0, tr("log.compressing", name=line.split("\\")[-1][:80]))
        else:
            rep.log("  " + line)

    code = run(cmd + ["/Qp", to_iscc_path(script, settings)], rep, on_line=on_line)
    if code != 0:
        raise CompileError(tr("err.iscc_failed", code=code))
    setup = output_dir / f"{OUTPUT_BASENAME}.exe"
    if not setup.exists():
        raise CompileError(tr("err.iscc_no_setup"))
    return output_dir


def group_by_disk(output_dir: Path) -> dict[int, list[Path]]:
    """{numéro de disque: [tranches .bin triées]} ; setup.exe va sur le disque 1."""
    disks: dict[int, list[Path]] = defaultdict(list)
    for p in output_dir.iterdir():
        m = _SLICE.match(p.name)
        if m:
            disks[int(m.group(1))].append(p)
    for files in disks.values():
        files.sort(key=lambda p: p.name.lower())
    if not disks:
        raise CompileError(tr("err.no_slices"))
    numbers = sorted(disks)
    if numbers != list(range(1, len(numbers) + 1)):
        raise CompileError(tr("err.disk_numbers", numbers=numbers))
    return dict(sorted(disks.items()))
