"""Paramètres persistants de l'application (JSON dans le dossier utilisateur)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    path = base / "GOGPhysical"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_work_dir() -> Path:
    return Path.home() / "GOGPhysical"


@dataclass
class Settings:
    work_dir: str = str(default_work_dir())
    innoextract_path: str = ""        # vide = détection automatique
    iscc_path: str = ""               # vide = détection automatique
    wine_path: str = ""               # hors Windows seulement
    language: str = "fr"              # langue préférée des installateurs (code GOG court)
    ui_theme: str = "dark"            # thème de l'interface : "auto", "dark" ou "light"
    ui_language: str = "auto"         # langue de l'interface (code de fichier i18n/locales, ou "auto")
    media: str = "dvd5"
    compression: str = "lzma2/fast"
    include_dlc: bool = True
    keep_intermediate: bool = True
    install_dir_root: str = r"{sd}\GOG Games"

    @classmethod
    def path(cls) -> Path:
        return config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def save(self) -> None:
        self.path().write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @property
    def work_path(self) -> Path:
        p = Path(self.work_dir).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return p
