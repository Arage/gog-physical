import json
from pathlib import Path

import pycdlib
import pytest

from gogphysical.gog.auth import extract_code, is_success_url, login_url
from gogphysical.gog.api import DownloadFile, _parse_downloads, _parse_size
from gogphysical.gog.checksum import bad_chunks, md5_file, parse_checksum_xml
from gogphysical.pipeline import compiler, gameinfo, iso as isomaker
from gogphysical.pipeline.iss import IssOptions, build_iss
from gogphysical.pipeline.media import MEDIA, LEGACY_MAX_SLICE, ISO_MAX_FILE, slice_layout
from gogphysical.pipeline.reporting import Reporter


def make_extracted(root: Path) -> Path:
    app = root / "app"
    (app / "bin").mkdir(parents=True)
    (app / "bin" / "game.exe").write_bytes(b"MZ" + b"\0" * 1000)
    (app / "manual.pdf").write_bytes(b"%PDF")
    (app / "__redist" / "DirectX").mkdir(parents=True)
    (app / "__redist" / "DirectX" / "DXSETUP.exe").write_bytes(b"MZ")
    (app / "__redist" / "MSVC2015").mkdir(parents=True)
    (app / "__redist" / "MSVC2015" / "VC_redist.x86.exe").write_bytes(b"MZ")
    (app / "goggame-1207658924.ico").write_bytes(b"\0\0\1\0")
    (app / "goggame-1207658924.info").write_text(json.dumps({
        "gameId": "1207658924", "name": "Test {Game}",
        "playTasks": [
            {"category": "game", "isPrimary": True, "name": "Test Game", "path": "bin\\game.exe", "workingDir": "bin", "type": "FileTask"},
            {"category": "document", "name": "Manual", "path": "manual.pdf", "type": "FileTask"},
            {"category": "other", "name": "Forum", "link": "https://gog.com", "type": "URLTask"},
        ],
    }))
    (root / "tmp").mkdir()
    (root / "commonappdata" / "Studio").mkdir(parents=True)
    (root / "commonappdata" / "Studio" / "cfg.ini").write_text("x")
    return root


def test_media_layouts_respect_limits():
    for m in MEDIA.values():
        lay = slice_layout(m, allow_large_slices=m.key == "bd100")
        assert 1 <= lay.slices_per_disk <= 26
        assert lay.slice_size * lay.slices_per_disk <= m.usable
        assert lay.slice_size <= ISO_MAX_FILE
        assert lay.slice_size % 2048 == 0
        if m.key != "bd100":
            assert lay.slice_size <= LEGACY_MAX_SLICE
    assert slice_layout(MEDIA["dvd5"]).slices_per_disk == 3


def test_auth_helpers():
    assert "client_id=46899977096215655" in login_url()
    url = "https://embed.gog.com/on_login_success?origin=client&code=ABC123"
    assert is_success_url(url)
    assert extract_code(url) == "ABC123"
    assert extract_code("ABC123") == "ABC123"


def test_parse_downloads():
    raw = [["English", {"windows": [
        {"manualUrl": "/downloads/the_game/en1installer0", "name": "The Game", "version": "1.2", "size": "1.5 GB"},
        {"manualUrl": "/downloads/the_game/en1installer1", "name": "The Game (Part 2 of 2)", "version": "1.2", "size": "4 GB"},
    ], "linux": []}]]
    prod = _parse_downloads(raw, 1, "The Game", False, "windows")
    files = prod.by_language["English"]
    assert len(files) == 2 and files[1].key == ("the_game", "en1installer1")
    assert _parse_size("1.5 GB") == int(1.5 * (1 << 30))
    assert DownloadFile.from_dict(files[0].to_dict()) == files[0]


def test_checksum_xml(tmp_path):
    import hashlib
    data = bytes(range(256)) * 100
    f = tmp_path / "setup_x.bin"
    f.write_bytes(data)
    c0 = hashlib.md5(data[:10000]).hexdigest()
    c1 = hashlib.md5(data[10000:]).hexdigest()
    xml = (f'<file name="setup_x.bin" available="1" md5="{hashlib.md5(data).hexdigest()}" chunks="2" total_size="{len(data)}">'
           f'<chunk id="0" from="0" to="9999" method="md5">{c0}</chunk>'
           f'<chunk id="1" from="10000" to="{len(data)-1}" method="md5">{c1}</chunk></file>')
    info = parse_checksum_xml(xml)
    assert info.total_size == len(data) and len(info.chunks) == 2
    assert md5_file(f) == info.md5
    assert bad_chunks(f, info) == []
    with open(f, "r+b") as fh:
        fh.seek(15000)
        fh.write(b"XX")
    assert [c.index for c in bad_chunks(f, info)] == [1]


def test_analyse_and_iss(tmp_path):
    root = make_extracted(tmp_path / "extracted")
    game = gameinfo.analyse(root, "Test {Game}", 1207658924)
    assert game.roots == {"app": "{app}", "commonappdata": "{commonappdata}"}
    assert [x.rel for x in game.sources if not x.recursive] == []
    assert "tmp" in game.ignored_roots
    assert game.primary.path == "bin\\game.exe"
    assert len(game.tasks) == 2
    assert {r.label for r in game.redists} == {"DirectX", "Visual C++"}
    assert game.icon.name == "goggame-1207658924.ico"

    opts = IssOptions(title='Test {Game} "Deluxe"', version="1.0", gog_id=1207658924,
                      layout=slice_layout(MEDIA["dvd5"]), output_dir=tmp_path / "out")
    text = build_iss(game, opts)
    assert "DiskSpanning=yes" in text and "SlicesPerDisk=3" in text and "DiskClusterSize=2048" in text
    assert "AppName=Test {{Game} \"Deluxe\"" in text
    assert "AppId={{" in text
    assert 'DestDir: "{commonappdata}"' in text
    assert "Tasks: redist" in text and "DXSETUP.exe" in text
    assert '{group}\\Documents\\Manual' in text
    assert "\r\n" in text


def test_group_and_iso(tmp_path):
    out = tmp_path / "output"
    out.mkdir()
    (out / "setup.exe").write_bytes(b"MZ" * 1000)
    for n in ("1a", "1b", "2a"):
        (out / f"setup-{n}.bin").write_bytes(n.encode() * 50000)
    disks = compiler.group_by_disk(out)
    assert list(disks) == [1, 2] and [p.name for p in disks[1]] == ["setup-1a.bin", "setup-1b.bin"]
    icon = tmp_path / "x.ico"
    icon.write_bytes(b"\0\0\1\0")
    images = isomaker.build_isos(disks, out / "setup.exe", tmp_path / "iso", "Bébé's Game: Édition", MEDIA["dvd5"], Reporter(), icon)
    assert len(images) == 2 and all(i.fits for i in images)
    iso = pycdlib.PyCdlib()
    iso.open(str(images[0].path))
    names = sorted(c.file_identifier().decode("utf-16-be") for c in iso.list_children(joliet_path="/") if c.is_file())
    assert names == ["LISEZMOI.txt", "autorun.inf", "autorun.ico", "setup-1a.bin", "setup-1b.bin", "setup.exe"] or \
        sorted(names) == sorted(["LISEZMOI.txt", "autorun.inf", "autorun.ico", "setup-1a.bin", "setup-1b.bin", "setup.exe"])
    udf = sorted(c.file_identifier().decode() for c in iso.list_children(udf_path="/") if c is not None and c.is_file())
    assert "setup-1b.bin" in udf
    iso.close()
    assert isomaker.volume_label("Bébé's Game: Édition", 2, 2) == "BEBE_S_GAME_E_D2"


def test_guess_title_version():
    from gogphysical.pipeline.project import guess_title, guess_version
    assert guess_title("setup_the_witcher_3_wild_hunt_4.04_(12345).exe") == "The Witcher 3 Wild Hunt"
    assert guess_version("setup_the_witcher_3_wild_hunt_4.04_(12345).exe") == "4.04"
    assert guess_title("setup_test_game_1.2.3_(64bit)_(12345).exe") == "Test Game"


def test_galaxy_layout_root_files(tmp_path):
    """Installateurs GOG récents : les fichiers du jeu sont à la racine de l'extraction."""
    root = tmp_path / "extracted"
    (root / "app").mkdir(parents=True)
    (root / "app" / "goggame-1453375253.ico").write_bytes(b"\0\0\1\0")
    (root / "app" / "webcache.zip").write_bytes(b"PK")
    (root / "commonappdata" / "GOG.com").mkdir(parents=True)
    (root / "Content" / "Maps").mkdir(parents=True)
    (root / "Content" / "Maps" / "farm.xnb").write_bytes(b"x" * 10)
    (root / "__redist" / "DirectX").mkdir(parents=True)
    (root / "__redist" / "DirectX" / "DXSETUP.exe").write_bytes(b"MZ")
    (root / "Stardew Valley.exe").write_bytes(b"MZ" * 10)
    (root / "SDL2.dll").write_bytes(b"MZ")
    (root / "goggame-1453375253.info").write_text(json.dumps({
        "gameId": "1453375253", "name": "Stardew Valley",
        "playTasks": [{"category": "game", "isPrimary": True, "name": "Stardew Valley", "path": "Stardew Valley.exe", "type": "FileTask"}],
    }))
    game = gameinfo.analyse(root, "Stardew Valley", 1453375253)
    dests = {(x.rel, x.dest, x.recursive) for x in game.sources}
    assert ("", "{app}", False) in dests
    assert ("Content", "{app}\\Content", True) in dests
    assert ("__redist", "{app}\\__redist", True) in dests
    assert ("app", "{app}", True) in dests
    assert game.primary.path == "Stardew Valley.exe"
    assert game.icon_inno == "{app}\\goggame-1453375253.ico"
    assert [r.inno_path for r in game.redists] == ["{app}\\__redist\\DirectX\\DXSETUP.exe"]
    assert game.total_size >= 10 + 20 + 2

    opts = IssOptions(title="Stardew Valley", version="1.6", gog_id=1453375253,
                      layout=slice_layout(MEDIA["dvd5"]), output_dir=tmp_path / "out",
                      path_mapper=lambda p: "C:\\x" + str(p)[len(str(tmp_path)):].replace("/", "\\"))
    text = build_iss(game, opts)
    assert 'Source: "C:\\x\\extracted\\*"; DestDir: "{app}"; Flags: ignoreversion\r\n' in text
    assert 'Source: "C:\\x\\extracted\\Content\\*"; DestDir: "{app}\\Content"; Flags: ignoreversion recursesubdirs createallsubdirs' in text
