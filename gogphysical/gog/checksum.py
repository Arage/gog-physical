"""Lecture des XML de sommes MD5 GOG et vérification des fichiers téléchargés."""
from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional


@dataclass
class Chunk:
    index: int
    start: int
    end: int  # inclus
    md5: str


@dataclass
class ChecksumInfo:
    name: str
    md5: str
    total_size: int
    chunks: list[Chunk] = field(default_factory=list)


def parse_checksum_xml(data: bytes | str) -> Optional[ChecksumInfo]:
    """Format : <file name md5 total_size chunks><chunk id from to method="md5">hash</chunk>..."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return None
    if root.tag != "file":
        return None
    chunks = []
    for c in root.findall("chunk"):
        if (c.get("method") or "md5").lower() != "md5":
            continue
        chunks.append(Chunk(int(c.get("id", 0)), int(c.get("from", 0)), int(c.get("to", 0)), (c.text or "").strip().lower()))
    return ChecksumInfo(
        name=root.get("name", ""),
        md5=(root.get("md5") or "").lower(),
        total_size=int(root.get("total_size") or 0),
        chunks=chunks,
    )


def md5_file(path: Path, progress: Optional[Callable[[int, int], None]] = None, block: int = 1 << 20) -> str:
    h = hashlib.md5()
    total = path.stat().st_size
    done = 0
    with open(path, "rb") as f:
        while True:
            buf = f.read(block)
            if not buf:
                break
            h.update(buf)
            done += len(buf)
            if progress:
                progress(done, total)
    return h.hexdigest()


def bad_chunks(path: Path, info: ChecksumInfo) -> list[Chunk]:
    """Retourne les morceaux dont le MD5 ne correspond pas (pour réparation ciblée)."""
    bad = []
    size = path.stat().st_size
    with open(path, "rb") as f:
        for c in info.chunks:
            if c.end >= size:
                bad.append(c)
                continue
            f.seek(c.start)
            remaining = c.end - c.start + 1
            h = hashlib.md5()
            while remaining:
                buf = f.read(min(remaining, 1 << 20))
                if not buf:
                    break
                h.update(buf)
                remaining -= len(buf)
            if h.hexdigest() != c.md5:
                bad.append(c)
    return bad
