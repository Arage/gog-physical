"""Traductions de l'interface.

Les textes sont rangés dans ``gogphysical/i18n/locales/<code>.json`` (un fichier
par langue, clés à plat du type ``"library.title"``). Pour ajouter une langue,
il suffit de copier ``en.json`` sous un nouveau nom (ex. ``de.json``), de
traduire les valeurs et de renseigner ``_meta.name`` : elle apparaît alors dans
les paramètres. Un dossier ``locales`` placé dans le dossier de configuration
de l'utilisateur est aussi lu (et prioritaire), pour tester une traduction sans
toucher au programme.

Les valeurs peuvent contenir des champs ``{nom}`` remplis par ``tr(clé, nom=...)``.
Une clé absente de la langue courante est cherchée en anglais, puis en français,
puis la clé elle-même est affichée.
"""
from __future__ import annotations

import json
import locale
from pathlib import Path
from typing import Optional

BUILTIN_DIR = Path(__file__).resolve().parent / "locales"
FALLBACKS = ("en", "fr")
DEFAULT = "fr"

_current = DEFAULT
_cache: dict[str, dict[str, str]] = {}


def _dirs() -> list[Path]:
    dirs = []
    try:
        from gogphysical.config import config_dir
        dirs.append(config_dir() / "locales")
    except Exception:
        pass
    dirs.append(BUILTIN_DIR)
    return dirs


def _load(code: str) -> dict[str, str]:
    if code in _cache:
        return _cache[code]
    data: dict[str, str] = {}
    for d in reversed(_dirs()):  # le dossier utilisateur écrase le dossier intégré
        f = d / f"{code}.json"
        if f.is_file():
            try:
                raw = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            data.update({k: v for k, v in raw.items() if isinstance(v, str)})
            meta = raw.get("_meta")
            if isinstance(meta, dict) and isinstance(meta.get("name"), str):
                data["_meta.name"] = meta["name"]
    _cache[code] = data
    return data


def available() -> dict[str, str]:
    """{code: nom affiché} des langues disponibles."""
    out: dict[str, str] = {}
    for d in _dirs():
        if d.is_dir():
            for f in sorted(d.glob("*.json")):
                out.setdefault(f.stem, _load(f.stem).get("_meta.name", f.stem))
    return dict(sorted(out.items(), key=lambda kv: kv[1].lower()))


def system_language() -> str:
    try:
        from PySide6.QtCore import QLocale
        code = QLocale.system().name()
    except Exception:
        code = (locale.getlocale()[0] or "")
    code = (code or "").split("_")[0].lower()
    return code if code in available() else "en"


def set_language(code: Optional[str]) -> str:
    global _current
    if not code or code == "auto":
        code = system_language()
    _current = code if code in available() else "en"
    return _current


def current() -> str:
    return _current


def tr(key: str, **kwargs) -> str:
    for code in (_current, *FALLBACKS):
        text = _load(code).get(key)
        if text is not None:
            break
    else:
        text = key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def plural(n: int, key: str, **kwargs) -> str:
    """Utilise ``key.one`` ou ``key.other`` selon ``n``."""
    return tr(f"{key}.{'one' if n == 1 else 'other'}", n=n, **kwargs)
