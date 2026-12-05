"""Interface en ligne de commande (pratique pour l'automatisation et le dépannage)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gogphysical.config import Settings
from gogphysical.pipeline.iss import COMPRESSIONS
from gogphysical.pipeline.media import MEDIA
from gogphysical.pipeline.reporting import ConsoleReporter


def _session():
    from gogphysical.gog.auth import GogSession
    s = GogSession()
    if not s.logged_in:
        sys.exit("Non connecté : lancez d'abord « gog-physical-cli login ».")
    return s


def cmd_login(args, settings) -> None:
    from gogphysical.gog.auth import GogSession, extract_code, login_url
    print("1. Ouvrez cette adresse et connectez-vous à GOG :\n\n   " + login_url() + "\n")
    print("2. Une fois connecté, la page devient blanche. Copiez l'adresse complète")
    print("   de la barre du navigateur (elle contient « on_login_success?...code= »).\n")
    code = extract_code(input("Adresse ou code : "))
    if not code:
        sys.exit("Aucun code trouvé.")
    GogSession().login_with_code(code)
    print("Connecté.")


def cmd_library(args, settings) -> None:
    from gogphysical.gog.api import GogApi
    for g in GogApi(_session()).library():
        print(f"{g.id:>12}  {g.title}")


def cmd_build(args, settings) -> None:
    from gogphysical.gog.api import LANG_TABLE, GogApi
    from gogphysical.pipeline.project import GameProject
    api = GogApi(_session())
    rep = ConsoleReporter()
    details = api.game_details(args.game_id)
    lang = LANG_TABLE.get(args.lang, args.lang)
    if lang not in details.base.by_language:
        sys.exit(f"Langue « {lang} » indisponible. Choix : {', '.join(details.languages)}")
    files = [f for f in details.base.by_language[lang] if args.patches or not f.is_patch]
    if args.dlc:
        for d in details.dlcs:
            files += [f for f in (d.by_language.get(lang) or d.by_language.get("English") or []) if not f.is_patch]
    proj = GameProject.open(settings, details.title, details.id)
    proj.download(api, files, rep)
    _report(proj.repack(rep, args.media, args.compression))


def cmd_repack(args, settings) -> None:
    from gogphysical.pipeline.project import GameProject
    rep = ConsoleReporter()
    from gogphysical.pipeline.extract import patches_in
    proj = GameProject.from_local(settings, Path(args.installers), args.title)
    proj.select(patches=[p.name for p in patches_in(Path(args.installers))] if args.patches else [])
    _report(proj.repack(rep, args.media, args.compression))


def _report(images) -> None:
    print("\nImages créées :")
    for i in images:
        print(f"  [{'OK' if i.fits else 'TROP GROS'}] {i.path}  ({i.size / 1e9:.2f} Go)")


def main(argv=None) -> int:
    settings = Settings.load()
    from gogphysical import i18n
    i18n.set_language(settings.ui_language)
    p = argparse.ArgumentParser(prog="gog-physical-cli", description="Installateurs GOG -> ISO DVD/Blu-ray")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login", help="se connecter au compte GOG")
    sub.add_parser("library", help="lister les jeux de la bibliothèque")

    def media_opts(sp):
        sp.add_argument("--media", choices=list(MEDIA), default=settings.media)
        sp.add_argument("--compression", choices=list(COMPRESSIONS), default=settings.compression)

    b = sub.add_parser("build", help="télécharger un jeu puis créer ses ISO")
    b.add_argument("game_id", type=int)
    b.add_argument("--lang", default=settings.language, help="code langue (fr, en, de...)")
    b.add_argument("--dlc", action="store_true", default=settings.include_dlc)
    b.add_argument("--patches", action="store_true", help="télécharger et graver aussi les patchs")
    media_opts(b)
    r = sub.add_parser("repack", help="créer les ISO à partir d'installateurs déjà téléchargés")
    r.add_argument("installers", help="dossier contenant setup_*.exe et les .bin")
    r.add_argument("--title")
    r.add_argument("--patches", action="store_true", help="graver aussi les patch_*.exe du dossier")
    media_opts(r)
    args = p.parse_args(argv)
    {"login": cmd_login, "library": cmd_library, "build": cmd_build, "repack": cmd_repack}[args.cmd](args, settings)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
