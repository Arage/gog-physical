"""Enchaînement local complet (extraction et ISCC simulés)."""
from pathlib import Path

from gogphysical.config import Settings
from gogphysical.pipeline import compiler, extract as extractor
from gogphysical.pipeline.project import GameProject
from gogphysical.pipeline.reporting import Reporter

from tests.test_pipeline import make_extracted


def test_local_repack(tmp_path, monkeypatch):
    inst = tmp_path / "inst"
    inst.mkdir()
    (inst / "setup_test_game_1.2.3_(64bit)_(12345).exe").write_bytes(b"MZ")
    (inst / "setup_test_game_1.2.3_(64bit)_(12345)-1.bin").write_bytes(b"x")
    settings = Settings(work_dir=str(tmp_path / "work"))

    def fake_extract(installers, out_dir, settings, rep):
        make_extracted(out_dir)
        return out_dir

    def fake_compile(script, output_dir, settings, rep):
        text = script.read_text(encoding="utf-8-sig")
        assert "SlicesPerDisk=12" in text  # BD-25
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "setup.exe").write_bytes(b"MZ" * 100)
        for n in ("1a", "1b", "2a"):
            (output_dir / f"setup-{n}.bin").write_bytes(b"0" * 4096)
        return output_dir

    monkeypatch.setattr(extractor, "extract", fake_extract)
    monkeypatch.setattr(compiler, "compile_iss", fake_compile)
    proj = GameProject.from_local(settings, inst, "Test Game")
    images = proj.repack(Reporter(), "bd25", "lzma2/normal")
    assert [i.path.name for i in images] == ["Test Game - Disque 1 sur 2.iso", "Test Game - Disque 2 sur 2.iso"]
    assert proj.is_done("iso")
    assert proj.state.version == "" or proj.state.version
    reopened = GameProject.open(settings, "Test Game")
    assert reopened.state.media == "bd25" and reopened.is_done("iso")


def _setup_dlc_project(tmp_path, monkeypatch):
    import json
    inst = tmp_path / "inst"
    inst.mkdir()
    (inst / "setup_witcher_3_4.04_(1).exe").write_bytes(b"MZ")
    (inst / "setup_witcher_3_hearts_of_stone_4.04_(2).exe").write_bytes(b"MZ")
    (inst / "patch_witcher_3_4.03_to_4.04_(3).exe").write_bytes(b"P" * 5000)
    settings = Settings(work_dir=str(tmp_path / "work"))

    def fake_extract(installers, out_dir, settings, rep):
        out_dir.mkdir(parents=True, exist_ok=True)
        if "hearts" in installers[0].name:
            (out_dir / "dlc" / "ep1").mkdir(parents=True)
            (out_dir / "dlc" / "ep1" / "content.bundle").write_bytes(b"x")
            (out_dir / "goggame-1.info").write_text(json.dumps({"gameId": "1", "rootGameId": "100", "name": "Hearts of Stone"}))
        else:
            make_extracted(out_dir)
            (out_dir / "goggame-100.info").write_text(json.dumps({"gameId": "100", "rootGameId": "100", "name": "The Witcher 3",
                "playTasks": [{"category": "game", "isPrimary": True, "name": "W3", "path": "bin\\\\game.exe", "type": "FileTask"}]}))
        return out_dir

    scripts = {}

    def fake_compile(script, output_dir, settings, rep):
        scripts[script.parent.name] = script.read_text(encoding="utf-8-sig")
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "setup.exe").write_bytes(b"MZ" * 100)
        for n in (("1a", "1b", "2a") if script.parent.name == "base" else ("1a",)):
            (output_dir / f"setup-{n}.bin").write_bytes(b"0" * 4096)
        return output_dir

    monkeypatch.setattr(extractor, "extract", fake_extract)
    monkeypatch.setattr(compiler, "compile_iss", fake_compile)
    proj = GameProject.from_local(settings, inst, "The Witcher 3")
    return proj, scripts


def test_dlc_on_separate_discs_and_patches(tmp_path, monkeypatch):
    import pycdlib
    proj, scripts = _setup_dlc_project(tmp_path, monkeypatch)
    proj.select(patches=["patch_witcher_3_4.03_to_4.04_(3).exe"])
    images = proj.repack(Reporter(), "dvd5")
    names = [i.path.name for i in images]
    assert names == ["The Witcher 3 - Disque 1 sur 2.iso", "The Witcher 3 - Disque 2 sur 2.iso", "The Witcher 3 - DLC.iso"]
    assert [p.kind for p in proj.parts()] == ["base", "dlc"]
    assert proj.state.gog_id == 100
    dlc = scripts["dlc"]
    assert "DefaultDirName={code:GetBaseDir}" in dlc
    assert 'Name: "dlc1"; Description: "Hearts of Stone"; Types: full' in dlc
    assert "Components: dlc1" in dlc
    assert "Uninstall\\{" in dlc and "_is1" in dlc
    assert "hearts" not in scripts["base"].lower()
    # Le patch est sur le dernier disque du jeu, dans Patchs/
    iso = pycdlib.PyCdlib()
    iso.open(str(images[1].path))
    files = [c.file_identifier().decode("utf-16-be") for c in iso.list_children(joliet_path="/Patchs") if c.is_file()]
    iso.close()
    assert "patch_witcher_3_4.03_to_4.04_(3).exe" in files


def test_patches_unselected_and_separate_iso(tmp_path, monkeypatch):
    from gogphysical.pipeline import iso as isomaker
    proj, _ = _setup_dlc_project(tmp_path, monkeypatch)
    images = proj.repack(Reporter(), "dvd5")
    assert not any("Patchs" in i.path.name for i in images)
    monkeypatch.setattr(isomaker, "free_space_last_disc", lambda *a: 0)
    proj.select(patches=["patch_witcher_3_4.03_to_4.04_(3).exe"])
    images = proj.make_isos(Reporter())
    assert images[-1].path.name == "The Witcher 3 - Patchs.iso"
