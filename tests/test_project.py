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
