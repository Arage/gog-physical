"""Analyse du dossier extrait : racines Inno, raccourcis GOG, icône, redistribuables."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# Dossiers produits par innoextract (constantes Inno sans accolades) -> constante Inno.
ROOT_CONSTANTS = {
    "app": "{app}",
    "commonappdata": "{commonappdata}",
    "userappdata": "{userappdata}",
    "localappdata": "{localappdata}",
    "userdocs": "{userdocs}",
    "commondocs": "{commondocs}",
    "commonfiles": "{commoncf}",
    "commoncf": "{commoncf}",
    "cf": "{commoncf}",
    "userpf": "{userpf}",
    "autopf": "{autopf}",
    "pf": "{commonpf}",
    "commonpf": "{commonpf}",
    "fonts": "{autofonts}",
    "win": "{win}",
    "sys": "{sys}",
    "syswow64": "{syswow64}",
}
# Racines que l'on n'embarque pas (fichiers techniques de l'installateur d'origine).
SKIPPED_ROOTS = {"tmp", "embedded"}


@dataclass
class PlayTask:
    name: str
    path: str               # relatif à {app}
    arguments: str = ""
    working_dir: str = ""   # relatif à {app}
    primary: bool = False
    category: str = "game"


@dataclass
class Redist:
    label: str
    inno_path: str          # ex. {app}\__redist\DirectX\DXSETUP.exe
    parameters: str
    msi: bool = False


@dataclass
class Source:
    """Un bloc de fichiers à embarquer : ``rel`` est relatif au dossier extrait
    ("" = racine), ``dest`` la destination Inno, ``recursive`` inclut les sous-dossiers."""
    rel: str
    dest: str
    recursive: bool = True


@dataclass
class ExtractedGame:
    root: Path
    sources: list[Source] = field(default_factory=list)
    ignored_roots: list[str] = field(default_factory=list)
    tasks: list[PlayTask] = field(default_factory=list)
    icon: Optional[Path] = None
    icon_inno: str = ""     # chemin de l'icône une fois installée, ex. {app}\goggame-1.ico
    redists: list[Redist] = field(default_factory=list)
    total_size: int = 0
    gog_id: Optional[str] = None

    @property
    def app_dir(self) -> Path:
        return self.root / "app"

    @property
    def roots(self) -> dict[str, str]:
        """Compatibilité : dossiers de premier niveau -> destination."""
        return {s.rel: s.dest for s in self.sources if s.rel}

    def app_dirs(self) -> list[Path]:
        """Dossiers dont le contenu est installé directement dans {app}."""
        return [self.root / s.rel if s.rel else self.root for s in self.sources if s.dest == "{app}"]

    @property
    def primary(self) -> Optional[PlayTask]:
        for t in self.tasks:
            if t.primary and t.category == "game":
                return t
        games = [t for t in self.tasks if t.category == "game"]
        return games[0] if games else None


def _dir_size(path: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, f))
            except OSError:
                pass
    return total


def _win(path: str) -> str:
    return path.replace("/", "\\").strip("\\")


def _read_info_files(dirs: list[Path], base_id: Optional[int]) -> tuple[Optional[dict], Optional[str]]:
    infos = []
    for f in [f for d in dirs for f in d.glob("goggame-*.info")]:
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        infos.append(data)
    if not infos:
        return None, None

    def score(d: dict) -> tuple:
        gid = str(d.get("gameId", ""))
        is_root = not d.get("rootGameId") or str(d.get("rootGameId")) == gid
        return (base_id is not None and gid == str(base_id), is_root, len(d.get("playTasks") or []))

    best = max(infos, key=score)
    return best, str(best.get("gameId", "")) or None


def read_info(extracted: Path) -> Optional[dict]:
    """goggame-*.info principal d'une extraction (racine ou app/) : sert à savoir
    si l'installateur est le jeu de base ou un DLC (rootGameId)."""
    infos = []
    for d in (extracted, extracted / "app"):
        for f in d.glob("goggame-*.info") if d.is_dir() else []:
            try:
                infos.append(json.loads(f.read_text(encoding="utf-8-sig")))
            except (OSError, ValueError):
                pass
    if not infos:
        return None
    roots = [i for i in infos if not i.get("rootGameId") or str(i.get("rootGameId")) == str(i.get("gameId"))]
    return roots[0] if roots else infos[0]


def _tasks_from_info(info: dict) -> list[PlayTask]:
    tasks = []
    for t in info.get("playTasks") or []:
        if t.get("type", "FileTask") != "FileTask" or not t.get("path"):
            continue
        tasks.append(
            PlayTask(
                name=t.get("name") or info.get("name") or Path(t["path"]).stem,
                path=_win(t["path"]),
                arguments=t.get("arguments") or "",
                working_dir=_win(t.get("workingDir") or ""),
                primary=bool(t.get("isPrimary")),
                category=t.get("category") or "game",
            )
        )
    return tasks


def _guess_task(game: "ExtractedGame", title: str) -> list[PlayTask]:
    """Sans fichier goggame-*.info : on prend le plus gros .exe hors redistribuables."""
    exclude = ("unins", "redist", "setup", "dxsetup", "vcredist", "crash", "launcher_install")
    exes = []
    for s in game.sources:
        if s.dest != "{app}" and not s.dest.startswith("{app}\\"):
            continue
        base = game.root / s.rel if s.rel else game.root
        prefix = Path(*s.dest.split("\\")[1:]) if s.dest != "{app}" else Path()
        found = base.rglob("*.exe") if s.recursive else base.glob("*.exe")
        for p in found:
            if not any(x in p.name.lower() for x in exclude) and "__redist" not in str(p).lower():
                exes.append((prefix / p.relative_to(base), p))
    if not exes:
        return []
    rel, _exe = max(exes, key=lambda e: (len(e[0].parts) <= 2, e[1].stat().st_size))
    return [PlayTask(name=title, path=str(rel).replace("/", "\\"), working_dir=str(rel.parent).replace("/", "\\").strip("."), primary=True)]


_REDIST_RULES = [
    # (fragment du nom en minuscules, libellé, paramètres silencieux)
    ("dxsetup.exe", "DirectX", "/silent"),
    ("vc_redist", "Visual C++", "/install /quiet /norestart"),
    ("vcredist_x86_2015", "Visual C++ 2015", "/install /quiet /norestart"),
    ("vcredist_x64_2015", "Visual C++ 2015", "/install /quiet /norestart"),
    ("vcredist_x86_2013", "Visual C++ 2013", "/install /quiet /norestart"),
    ("vcredist_x64_2013", "Visual C++ 2013", "/install /quiet /norestart"),
    ("vcredist_x86_2012", "Visual C++ 2012", "/install /quiet /norestart"),
    ("vcredist_x64_2012", "Visual C++ 2012", "/install /quiet /norestart"),
    ("vcredist", "Visual C++", "/q /norestart"),
    ("oalinst.exe", "OpenAL", "/s"),
    ("physx", "PhysX", "/quiet"),
    ("dotnetfx", ".NET Framework", "/q /norestart"),
    ("ndp4", ".NET Framework", "/q /norestart"),
    ("xnafx", "XNA Framework", "/quiet"),
]


def _find_redists(root: Path, sources: list[Source]) -> list[Redist]:
    found: list[Redist] = []
    seen = set()
    for src in sources:
        base = root / src.rel if src.rel else root
        const = src.dest
        for p in (base.rglob("*") if src.recursive else base.glob("*")):
            if not p.is_file() or p.suffix.lower() not in (".exe", ".msi"):
                continue
            low = str(p.relative_to(base)).lower().replace("\\", "/")
            if "redist" not in low and "directx" not in low and "physx" not in low:
                continue
            name = p.name.lower()
            for frag, label, params in _REDIST_RULES:
                if frag in name:
                    if p.suffix.lower() == ".msi":
                        params = "/qn /norestart"
                    inno = const + "\\" + _win(str(p.relative_to(base)))
                    if inno.lower() not in seen:
                        seen.add(inno.lower())
                        found.append(Redist(label, inno, params, msi=p.suffix.lower() == ".msi"))
                    break
    return found


def analyse(root: Path, title: str, base_id: Optional[int] = None) -> ExtractedGame:
    """Inventorie le dossier extrait par innoextract.

    - ``app/`` et les dossiers de constantes Inno connues (commonappdata…) vont vers
      leur constante ;
    - les installateurs GOG récents (format Galaxy) déposent les fichiers du jeu
      directement à la racine de l'extraction : fichiers et dossiers de la racine
      sont donc installés dans {app} ;
    - ``tmp`` (fichiers temporaires de l'installateur d'origine) est ignoré.
    """
    game = ExtractedGame(root=root)
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        name = d.name.lower()
        if name in SKIPPED_ROOTS:
            game.ignored_roots.append(d.name)
        elif name in ROOT_CONSTANTS:
            game.sources.append(Source(d.name, ROOT_CONSTANTS[name]))
        else:
            game.sources.append(Source(d.name, "{app}\\" + d.name))
    if any(p.is_file() for p in root.iterdir()):
        game.sources.append(Source("", "{app}", recursive=False))
    if not game.sources:
        from gogphysical.i18n import tr
        raise ValueError(tr("err.extract_empty"))

    app_dirs = game.app_dirs()
    info, gid = _read_info_files(app_dirs, base_id)
    game.gog_id = gid or (str(base_id) if base_id else None)
    game.tasks = _tasks_from_info(info) if info else []
    if not game.tasks:
        game.tasks = _guess_task(game, title)
    candidates: list[Path] = []
    for d in app_dirs:
        if game.gog_id:
            candidates.append(d / f"goggame-{game.gog_id}.ico")
        candidates += sorted(d.glob("goggame-*.ico"))
    for d in app_dirs:
        candidates += sorted(d.glob("*.ico"))
    for cand in candidates:
        if cand.exists():
            game.icon = cand
            game.icon_inno = "{app}\\" + cand.name
            break
    game.redists = _find_redists(root, game.sources)
    total = 0
    for s in game.sources:
        if s.recursive:
            total += _dir_size(root / s.rel)
        else:
            total += sum(p.stat().st_size for p in root.iterdir() if p.is_file())
    game.total_size = total
    return game
