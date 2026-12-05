"""Cohérence des fichiers de langue."""
import json
import re
import string
from pathlib import Path

from gogphysical import i18n

LOCALES = Path(i18n.__file__).parent / "locales"
SRC = Path(i18n.__file__).parent.parent


def _load(code):
    data = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    data.pop("_meta")
    return data


def _fields(text):
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


def test_same_keys_and_placeholders():
    fr, en = _load("fr"), _load("en")
    assert set(fr) == set(en)
    for k in fr:
        assert _fields(fr[k]) == _fields(en[k]), k


def test_every_key_used_in_code_exists():
    fr = _load("fr")
    used = set()
    for py in SRC.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        used |= set(re.findall(r'\btr\(\s*"([a-z0-9_.]+)"', text))
        used |= {k + ".one" for k in re.findall(r'\bplural\([^,]+,\s*"([a-z0-9_.]+)"', text)}
        used |= {k + ".other" for k in re.findall(r'\bplural\([^,]+,\s*"([a-z0-9_.]+)"', text)}
    missing = {k for k in used if k not in fr and not k.endswith((".", "_"))}
    assert not missing, missing


def test_switch_language():
    assert {"fr", "en"} <= set(i18n.available())
    i18n.set_language("en")
    assert i18n.tr("nav.settings") == "Settings"
    assert i18n.plural(2, "library.count") == "2 games"
    i18n.set_language("fr")
    assert i18n.tr("nav.settings") == "Paramètres"
    assert i18n.tr("clé.inconnue") == "clé.inconnue"
