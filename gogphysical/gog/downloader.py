"""Téléchargement des installateurs hors ligne avec reprise et vérification MD5.

Logique inspirée de gogrepoc : on suit la redirection de www.gog.com/downloads/...
vers le CDN, on télécharge dans un fichier .part (reprise via Range), puis on
contrôle le MD5 donné par le XML de sommes ; en cas d'écart, seuls les morceaux
défectueux sont retéléchargés.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import unquote, urlparse

from gogphysical.gog.api import DownloadFile, GogApi
from gogphysical.i18n import tr
from gogphysical.gog.checksum import ChecksumInfo, bad_chunks, md5_file, parse_checksum_xml
from gogphysical.pipeline.reporting import Reporter

BLOCK = 1 << 20


class DownloadError(Exception):
    pass


def _filename_from_response(url: str) -> str:
    return unquote(os.path.basename(urlparse(url).path))


class Downloader:
    def __init__(self, api: GogApi, reporter: Reporter) -> None:
        self.api = api
        self.session = api.session
        self.rep = reporter

    def download_all(self, files: Iterable[DownloadFile], dest: Path) -> list[Path]:
        files = list(files)
        dest.mkdir(parents=True, exist_ok=True)
        downlinks: dict[tuple[str, str], str] = {}
        for pid in sorted({f.product_id for f in files}):
            downlinks.update(self.api.downlinks(pid))
        out = []
        for i, f in enumerate(files, 1):
            self.rep.check()
            self.rep.log(f"[{i}/{len(files)}] {f.product_title} — {f.description}")
            out.append(self.download_one(f, dest, downlinks.get(f.key)))
        return out

    def download_one(self, f: DownloadFile, dest: Path, downlink: Optional[str]) -> Path:
        checksum: Optional[ChecksumInfo] = None
        xml = self.api.checksum_xml(downlink)
        if xml:
            checksum = parse_checksum_xml(xml)
        if checksum and checksum.name:
            f.filename = checksum.name
            f.size = checksum.total_size or f.size
            f.md5 = checksum.md5

        # Déjà présent et valide ?
        if f.filename:
            target = dest / f.filename
            if target.exists() and self._verify(target, checksum, quiet=True):
                self.rep.log("  ✓ " + tr("log.already_downloaded", name=f.filename))
                return target

        target = self._fetch(f, dest)
        if checksum is None:
            self.rep.log("  ⚠ " + tr("log.no_md5"))
            return target
        if not self._verify(target, checksum):
            self._repair(f, target, checksum)
            if not self._verify(target, checksum):
                raise DownloadError(tr("err.corrupt", name=target.name))
        return target

    # -----------------------------------------------------------------------
    def _open(self, f: DownloadFile, start: int = 0, end: Optional[int] = None):
        headers = {}
        if start or end is not None:
            headers["Range"] = f"bytes={start}-{'' if end is None else end}"
        r = self.session.get(f.href, headers=headers, stream=True, allow_redirects=True, timeout=60)
        if r.status_code not in (200, 206):
            raise DownloadError(tr("err.http", code=r.status_code, name=f.description))
        return r

    def _fetch(self, f: DownloadFile, dest: Path) -> Path:
        r = self._open(f)
        name = f.filename or _filename_from_response(r.url)
        f.filename = name
        target = dest / name
        part = dest / (name + ".part")
        total = int(r.headers.get("Content-Length") or 0) or f.size
        f.size = total or f.size
        start = part.stat().st_size if part.exists() else 0
        if start and total and start < total:
            r.close()
            r = self._open(f, start=start)
            if r.status_code != 206:  # le serveur ignore Range : on repart de zéro
                start = 0
        elif start >= total > 0:
            r.close()
            part.replace(target)
            return target
        else:
            start = 0
        mode = "ab" if start else "wb"
        done = start
        with open(part, mode) as out:
            for buf in r.iter_content(BLOCK):
                self.rep.check()
                out.write(buf)
                done += len(buf)
                self.rep.progress(done, total, tr("log.downloading", name=name))
        r.close()
        part.replace(target)
        self.rep.log(f"  ↓ {name} ({done / (1 << 20):.1f} {tr('units.mb')})")
        return target

    def _verify(self, path: Path, checksum: Optional[ChecksumInfo], quiet: bool = False) -> bool:
        if checksum is None:
            return path.exists()
        if checksum.total_size and path.stat().st_size != checksum.total_size:
            if not quiet:
                self.rep.log("  ✗ " + tr("log.bad_size", name=path.name))
            return False
        if not checksum.md5:
            return True
        cache = path.with_name(path.name + ".md5")
        if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
            if cache.read_text(encoding="ascii").strip() == checksum.md5:
                return True
        digest = md5_file(path, lambda d, t: self.rep.progress(d, t, tr("log.verifying", name=path.name)))
        ok = digest == checksum.md5
        if not quiet:
            self.rep.log("  " + tr("log.md5_ok" if ok else "log.md5_bad", name=path.name))
        # Mémorise la vérification pour ne pas recalculer plus tard
        if ok:
            cache.write_text(digest, encoding="ascii")
        return ok

    def _repair(self, f: DownloadFile, path: Path, checksum: ChecksumInfo) -> None:
        if not checksum.chunks:
            self.rep.log("  ↻ " + tr("log.full_redownload"))
            path.unlink()
            self._fetch(f, path.parent)
            return
        size = checksum.total_size
        with open(path, "r+b") as fh:
            if size and fh.seek(0, 2) != size:
                fh.truncate(size)
        bads = bad_chunks(path, checksum)
        self.rep.log("  ↻ " + tr("log.repair", bad=len(bads), total=len(checksum.chunks)))
        for c in bads:
            self.rep.check()
            r = self._open(f, c.start, c.end)
            if r.status_code != 206:
                raise DownloadError(tr("err.no_range"))
            with open(path, "r+b") as fh:
                fh.seek(c.start)
                for buf in r.iter_content(BLOCK):
                    fh.write(buf)
            r.close()


def save_manifest(path: Path, files: list[DownloadFile]) -> None:
    path.write_text(json.dumps([f.to_dict() for f in files], indent=2, ensure_ascii=False), encoding="utf-8")


def load_manifest(path: Path) -> list[DownloadFile]:
    try:
        return [DownloadFile.from_dict(d) for d in json.loads(path.read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        return []
