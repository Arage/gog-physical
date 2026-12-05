"""Génération du script Inno Setup (.iss) multi-disque.

Le script produit un setup.exe + des tranches setup-<disque><lettre>.bin.
Avec DiskSpanning, l'installateur cherche chaque tranche à côté de setup.exe ;
s'il ne la trouve pas, il affiche « Veuillez insérer le disque N » : le joueur
change de disque et clique OK, sans rien copier à la main.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from gogphysical.pipeline.gameinfo import ExtractedGame
from gogphysical.pipeline.media import SliceLayout

OUTPUT_BASENAME = "setup"
APPID_NAMESPACE = uuid.UUID("6f1d3c52-8a0e-4b8e-9d4c-7c1b2f0a9e11")

COMPRESSIONS = {
    "none": "Aucune (le plus rapide, plus de disques)",
    "lzma2/fast": "LZMA2 rapide (recommandé)",
    "lzma2/normal": "LZMA2 normale",
    "lzma2/max": "LZMA2 maximale (lent)",
}

# Fichiers de langue livrés avec Inno Setup 6.
LANGUAGES = [
    ("english", "compiler:Default.isl"),
    ("french", "compiler:Languages\\French.isl"),
    ("german", "compiler:Languages\\German.isl"),
    ("spanish", "compiler:Languages\\Spanish.isl"),
    ("italian", "compiler:Languages\\Italian.isl"),
    ("polish", "compiler:Languages\\Polish.isl"),
    ("brazilianportuguese", "compiler:Languages\\BrazilianPortuguese.isl"),
    ("russian", "compiler:Languages\\Russian.isl"),
]

CUSTOM_MESSAGES = {
    "RedistTask": {
        "english": "Install required components (DirectX, Visual C++...)",
        "french": "Installer les composants requis (DirectX, Visual C++...)",
        "german": "Erforderliche Komponenten installieren (DirectX, Visual C++...)",
        "spanish": "Instalar los componentes necesarios (DirectX, Visual C++...)",
        "italian": "Installa i componenti necessari (DirectX, Visual C++...)",
        "polish": "Zainstaluj wymagane składniki (DirectX, Visual C++...)",
        "brazilianportuguese": "Instalar componentes necessários (DirectX, Visual C++...)",
        "russian": "Установить необходимые компоненты (DirectX, Visual C++...)",
    },
    "DlcTypeFull": {
        "english": "All DLC", "french": "Tous les DLC", "german": "Alle DLCs", "spanish": "Todos los DLC",
        "italian": "Tutti i DLC", "polish": "Wszystkie DLC", "brazilianportuguese": "Todos os DLC",
        "russian": "Все DLC",
    },
    "DlcTypeCustom": {
        "english": "Custom selection", "french": "Sélection personnalisée", "german": "Benutzerdefiniert",
        "spanish": "Selección personalizada", "italian": "Selezione personalizzata", "polish": "Wybór własny",
        "brazilianportuguese": "Seleção personalizada", "russian": "Выборочно",
    },
    "DlcNoBase": {
        "english": "The base game does not seem to be installed. Choose the folder where it is installed.",
        "french": "Le jeu de base ne semble pas installé. Choisissez le dossier où il est installé.",
        "german": "Das Hauptspiel scheint nicht installiert zu sein. Wählen Sie seinen Installationsordner.",
        "spanish": "El juego base no parece estar instalado. Elija la carpeta donde está instalado.",
        "italian": "Il gioco base non sembra installato. Scegli la cartella in cui è installato.",
        "polish": "Gra podstawowa nie jest zainstalowana. Wybierz folder, w którym jest zainstalowana.",
        "brazilianportuguese": "O jogo base não parece estar instalado. Escolha a pasta onde ele está instalado.",
        "russian": "Основная игра, похоже, не установлена. Укажите папку, в которой она установлена.",
    },
    "RedistStatus": {
        "english": "Installing %1...",
        "french": "Installation de %1...",
        "german": "%1 wird installiert...",
        "spanish": "Instalando %1...",
        "italian": "Installazione di %1...",
        "polish": "Instalowanie %1...",
        "brazilianportuguese": "Instalando %1...",
        "russian": "Установка %1...",
    },
}


@dataclass
class IssOptions:
    title: str
    version: str
    gog_id: Optional[int]
    layout: SliceLayout
    output_dir: Path
    compression: str = "lzma2/fast"
    install_dir_root: str = r"{sd}\GOG Games"
    publisher: str = "GOG.com"
    path_mapper: Callable[[Path], str] = field(default=lambda p: str(Path(p).resolve()))


def q(value: str) -> str:
    """Chaîne Inno entre guillemets (les guillemets sont doublés)."""
    return '"' + value.replace('"', '""') + '"'


def esc_const(value: str) -> str:
    """Texte littéral dans un champ qui interprète les constantes {..}."""
    return value.replace("{", "{{")


def esc_const_path(dest: str) -> str:
    """Destination Inno : on garde la constante de tête, on échappe le reste."""
    if dest.startswith("{") and "}" in dest:
        head, _, tail = dest.partition("}")
        return head + "}" + esc_const(tail)
    return esc_const(dest)


def safe_dirname(title: str) -> str:
    bad = '<>:"/\\|?*'
    title = title.replace(": ", " - ").replace(":", "-")
    name = "".join("_" if c in bad or ord(c) < 32 else c for c in title).strip(" .")
    return name or "Game"


def app_guid(opts: IssOptions, suffix: str = "") -> str:
    seed = f"gog-physical:{opts.gog_id or opts.title}{suffix}"
    return "{" + str(uuid.uuid5(APPID_NAMESPACE, seed)).upper() + "}"


def app_id(opts: IssOptions, suffix: str = "") -> str:
    """Valeur de la directive AppId (accolade ouvrante doublée)."""
    return "{" + app_guid(opts, suffix)


def build_iss(game: ExtractedGame, opts: IssOptions) -> str:
    m = opts.path_mapper
    title_c = esc_const(opts.title)
    primary = game.primary
    L: list[str] = []
    w = L.append

    w("; Script généré par GOG Physical — installation multi-disque")
    w(f"; Jeu : {opts.title} (GOG {opts.gog_id or '?'}) version {opts.version or '?'}")
    w("")
    w("[Setup]")
    w(f"AppId={app_id(opts)}")
    w(f"AppName={title_c}")
    w(f"AppVersion={esc_const(opts.version or '1.0')}")
    w(f"AppVerName={title_c} {esc_const(opts.version or '')}".rstrip())
    w(f"AppPublisher={esc_const(opts.publisher)}")
    w("AppPublisherURL=https://www.gog.com/")
    w(f"DefaultDirName={opts.install_dir_root}\\{esc_const(safe_dirname(opts.title))}")
    w(f"DefaultGroupName={esc_const(safe_dirname(opts.title))}")
    w("DisableProgramGroupPage=yes")
    w("PrivilegesRequired=admin")
    w("PrivilegesRequiredOverridesAllowed=dialog")
    w("WizardStyle=modern")
    w("ShowLanguageDialog=auto")
    w("UsedUserAreasWarning=no")
    w("SetupLogging=yes")
    w(f"OutputDir={m(opts.output_dir)}")
    w(f"OutputBaseFilename={OUTPUT_BASENAME}")
    if game.icon:
        w(f"SetupIconFile={m(game.icon)}")
        w(f"UninstallDisplayIcon={game.icon_inno}")
    elif primary:
        w(f"UninstallDisplayIcon={{app}}\\{primary.path}")
    w(f"Compression={opts.compression}")
    if opts.compression.startswith("lzma"):
        w("LZMAUseSeparateProcess=yes")
        w("LZMANumBlockThreads=4")
    w("SolidCompression=no")
    for line in opts.layout.iss_lines():
        w(line)
    w("")

    w("[Languages]")
    for name, isl in LANGUAGES:
        w(f"Name: {q(name)}; MessagesFile: {q(isl)}")
    w("")

    w("[CustomMessages]")
    for key, per_lang in CUSTOM_MESSAGES.items():
        for lang, text in per_lang.items():
            w(f"{lang}.{key}={text}")
    w("")

    w("[Tasks]")
    w('Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"')
    if game.redists:
        w('Name: "redist"; Description: "{cm:RedistTask}"')
    w("")

    w("[Files]")
    L.extend(_files_lines(game, m))
    w("")

    w("[Icons]")
    for t in game.tasks:
        workdir = "{app}" + ("\\" + t.working_dir if t.working_dir else "")
        params = f"; Parameters: {q(esc_const(t.arguments))}" if t.arguments else ""
        group = "{group}" if t.category == "game" else "{group}\\Documents"
        w(f"Name: {q(group + chr(92) + esc_const(safe_dirname(t.name)))}; Filename: {q('{app}' + chr(92) + t.path)}; WorkingDir: {q(workdir)}{params}")
    if primary:
        workdir = "{app}" + ("\\" + primary.working_dir if primary.working_dir else "")
        params = f"; Parameters: {q(esc_const(primary.arguments))}" if primary.arguments else ""
        w(f"Name: {q('{autodesktop}' + chr(92) + esc_const(safe_dirname(opts.title)))}; Filename: {q('{app}' + chr(92) + primary.path)}; WorkingDir: {q(workdir)}{params}; Tasks: desktopicon")
    w('Name: "{group}\\{cm:UninstallProgram,' + esc_const(safe_dirname(opts.title)).replace(",", "") + '}"; Filename: "{uninstallexe}"')
    w("")

    w("[Run]")
    for r in game.redists:
        status = "{cm:RedistStatus," + r.label.replace(",", " ") + "}"
        if r.msi:
            w(f"Filename: \"msiexec.exe\"; Parameters: {q('/i ' + chr(34) + r.inno_path + chr(34) + ' ' + r.parameters)}; StatusMsg: {q(status)}; Tasks: redist; Flags: waituntilterminated skipifdoesntexist")
        else:
            w(f"Filename: {q(r.inno_path)}; Parameters: {q(r.parameters)}; StatusMsg: {q(status)}; Tasks: redist; Flags: waituntilterminated skipifdoesntexist")
    if primary:
        workdir = "{app}" + ("\\" + primary.working_dir if primary.working_dir else "")
        w(
            f"Filename: {q('{app}' + chr(92) + primary.path)}; WorkingDir: {q(workdir)}; "
            f"Description: {q('{cm:LaunchProgram,' + title_c.replace(',', '') + '}')}; "
            "Flags: nowait postinstall skipifsilent unchecked"
        )
    w("")
    return "\r\n".join(L) + "\r\n"


def _files_lines(game: ExtractedGame, m: Callable[[Path], str], components: str = "") -> list[str]:
    out = []
    comp = f"; Components: {components}" if components else ""
    for s in game.sources:
        src = m(game.root / s.rel if s.rel else game.root).rstrip("\\/") + "\\*"
        flags = "ignoreversion recursesubdirs createallsubdirs" if s.recursive else "ignoreversion"
        out.append(f"Source: {q(src)}; DestDir: {q(esc_const_path(s.dest))}{comp}; Flags: {flags}")
    return out


def pascal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def build_dlc_iss(dlcs: list[tuple[str, ExtractedGame]], opts: IssOptions) -> str:
    """Installateur séparé pour les DLC, installé dans le dossier du jeu de base.

    Le dossier est retrouvé grâce à la clé de désinstallation créée par
    l'installateur du jeu de base (même AppId). Chaque DLC est un composant
    que l'on peut cocher ou décocher pendant l'installation.
    """
    m = opts.path_mapper
    name = f"{opts.title} - DLC"
    base_key = f"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{app_guid(opts)}_is1"
    default_dir = f"{opts.install_dir_root}\\{esc_const(safe_dirname(opts.title))}"
    L: list[str] = []
    w = L.append
    w("; Script généré par GOG Physical — DLC (disques séparés du jeu de base)")
    w(f"; Jeu : {opts.title} (GOG {opts.gog_id or '?'}) — {len(dlcs)} DLC")
    w("")
    w("[Setup]")
    w(f"AppId={app_id(opts, ':dlc')}")
    w(f"AppName={esc_const(name)}")
    w(f"AppVersion={esc_const(opts.version or '1.0')}")
    w(f"AppPublisher={esc_const(opts.publisher)}")
    w("AppPublisherURL=https://www.gog.com/")
    w("DefaultDirName={code:GetBaseDir}")
    w("AppendDefaultDirName=no")
    w("DirExistsWarning=no")
    w("UsePreviousAppDir=no")
    w("DisableProgramGroupPage=yes")
    w(f"UninstallDisplayName={esc_const(name)}")
    w("PrivilegesRequired=admin")
    w("PrivilegesRequiredOverridesAllowed=dialog")
    w("WizardStyle=modern")
    w("ShowLanguageDialog=auto")
    w("UsedUserAreasWarning=no")
    w("SetupLogging=yes")
    w(f"OutputDir={m(opts.output_dir)}")
    w(f"OutputBaseFilename={OUTPUT_BASENAME}")
    icon = next((g.icon for _, g in dlcs if g.icon), None)
    if icon:
        w(f"SetupIconFile={m(icon)}")
    w(f"Compression={opts.compression}")
    if opts.compression.startswith("lzma"):
        w("LZMAUseSeparateProcess=yes")
        w("LZMANumBlockThreads=4")
    w("SolidCompression=no")
    for line in opts.layout.iss_lines():
        w(line)
    w("")
    w("[Languages]")
    for lang, isl in LANGUAGES:
        w(f"Name: {q(lang)}; MessagesFile: {q(isl)}")
    w("")
    w("[CustomMessages]")
    for key, per_lang in CUSTOM_MESSAGES.items():
        for lang, text in per_lang.items():
            w(f"{lang}.{key}={text}")
    w("")
    w("[Types]")
    w('Name: "full"; Description: "{cm:DlcTypeFull}"')
    w('Name: "custom"; Description: "{cm:DlcTypeCustom}"; Flags: iscustom')
    w("")
    w("[Components]")
    for i, (title, _g) in enumerate(dlcs, 1):
        w(f'Name: "dlc{i}"; Description: {q(esc_const(title))}; Types: full')
    w("")
    w("[Files]")
    for i, (_title, g) in enumerate(dlcs, 1):
        L.extend(_files_lines(g, m, f"dlc{i}"))
    w("")
    w("[Code]")
    w("function BaseDirFrom(RootKey: Integer; var Dir: String): Boolean;")
    w("begin")
    w(f"  Result := RegQueryStringValue(RootKey, {pascal(base_key)}, 'InstallLocation', Dir) and (Dir <> '');")
    w("end;")
    w("")
    w("function GetBaseDir(Param: String): String;")
    w("var")
    w("  Dir: String;")
    w("begin")
    w("  if BaseDirFrom(HKLM, Dir) or BaseDirFrom(HKCU, Dir) then")
    w("    Result := RemoveBackslashUnlessRoot(Dir)")
    w("  else")
    w(f"    Result := ExpandConstant({pascal(default_dir)});")
    w("end;")
    w("")
    w("procedure InitializeWizard;")
    w("var")
    w("  Dir: String;")
    w("begin")
    w("  if not (BaseDirFrom(HKLM, Dir) or BaseDirFrom(HKCU, Dir)) then")
    w("    MsgBox(CustomMessage('DlcNoBase'), mbInformation, MB_OK);")
    w("end;")
    w("")
    return "\r\n".join(L) + "\r\n"


def write_text(text: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8-sig", newline="")
    return path


def write_iss(game: ExtractedGame, opts: IssOptions, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # UTF-8 avec BOM : ISCC 6 lit correctement les accents.
    path.write_text(build_iss(game, opts), encoding="utf-8-sig", newline="")
    return path
