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
class ExtractedGame:
    root: Path
    roots: dict[str, str] = field(default_factory=dict)   # dossier -> constante Inno
    ignored_roots: list[str] = field(default_factory=list)
    tasks: list[PlayTask] = field(default_factory=list)
    icon: Optional[Path] = None
    redists: list[Redist] = field(default_factory=list)
    total_size: int = 0
    gog_id: Optional[str] = None

    @property
    def app_dir(self) -> Path:
        return self.root / "app"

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


def _read_info_files(app: Path, base_id: Optional[int]) -> tuple[Optional[dict], Optional[str]]:
    infos = []
    for f in app.glob("goggame-*.info"):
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


def _guess_task(app: Path, title: str) -> list[PlayTask]:
    """Sans fichier goggame-*.info : on prend le plus gros .exe hors redistribuables."""
    exclude = ("unins", "redist", "setup", "dxsetup", "vcredist", "crash", "launcher_install")
    exes = [
        p for p in app.rglob("*.exe")
        if not any(x in p.name.lower() for x in exclude) and "__redist" not in str(p).lower()
    ]
    if not exes:
        return []
    exe = max(exes, key=lambda p: (len(p.relative_to(app).parts) <= 2, p.stat().st_size))
    rel = exe.relative_to(app)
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


def _find_redists(root: Path, roots: dict[str, str]) -> list[Redist]:
    found: list[Redist] = []
    seen = set()
    for folder, const in roots.items():
        base = root / folder
        for p in base.rglob("*"):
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
    game = ExtractedGame(root=root)
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        name = d.name.lower()
        if name in SKIPPED_ROOTS:
            game.ignored_roots.append(d.name)
        elif name in ROOT_CONSTANTS:
            game.roots[d.name] = ROOT_CONSTANTS[name]
        else:
            game.ignored_roots.append(d.name)
    if "app" not in {k.lower() for k in game.roots}:
        raise ValueError("Le dossier extrait ne contient pas de dossier 'app' : installateur non reconnu.")
    app = game.app_dir
    info, gid = _read_info_files(app, base_id)
    game.gog_id = gid or (str(base_id) if base_id else None)
    game.tasks = _tasks_from_info(info) if info else []
    if not game.tasks:
        game.tasks = _guess_task(app, title)
    for cand in ([app / f"goggame-{game.gog_id}.ico"] if game.gog_id else []) + sorted(app.glob("goggame-*.ico")) + sorted(app.glob("*.ico")):
        if cand.exists():
            game.icon = cand
            break
    game.redists = _find_redists(root, game.roots)
    game.total_size = sum(_dir_size(root / d) for d in game.roots)
    return game
