<p align="center"><img src="gogphysical/assets/logo.png" alt="GOG Physical" width="220"></p>

<p align="center"><a href="README.md">English</a> · <b>Français</b></p>

# GOG Physical

Application de bureau (Python + PySide6, thème flat sombre ou clair) qui transforme les
**installateurs hors ligne** de votre bibliothèque GOG en **images ISO DVD ou Blu-ray**.
Pour les gros jeux, l'installation démarre depuis le disque 1 et demande les
disques suivants au fur et à mesure : rien à copier ni à assembler à la main.

## Fonctionnement

1. **Connexion GOG** : page officielle de GOG (vue web intégrée ou navigateur).
   L'application ne voit jamais votre mot de passe : elle reçoit un jeton OAuth,
   stocké dans `%APPDATA%\GOGPhysical\token.json`.
2. **Bibliothèque** : liste de vos jeux avec jaquettes et recherche.
3. **Téléchargement** : `setup_*.exe` + tous les `.bin` de la langue choisie, les
   DLC cochés et, si on les coche, les patchs (`patch_*.exe`, décochés par défaut). Reprise automatique et vérification MD5 avec les sommes publiées par
   GOG ; si un fichier est abîmé, seuls les morceaux fautifs sont retéléchargés.
4. **Extraction** avec `innoextract --gog` (jeu de base puis DLC dans le même dossier).
5. **Nouveau script Inno Setup** (`build/setup.iss`) : fichiers du jeu, raccourcis lus
   dans `goggame-*.info`, icône, composants DirectX / Visual C++ détectés, et surtout
   le **découpage multi-disque** (`DiskSpanning`, `SlicesPerDisk`, `DiskSliceSize`)
   calculé pour le format choisi.
6. **Compilation** avec `ISCC.exe` : `setup.exe` + `setup-1a.bin`, `setup-1b.bin`, `setup-2a.bin`…
7. **Une ISO par disque** (ISO 9660 + Joliet + UDF) : le disque 1 contient
   `setup.exe`, `autorun.inf` et ses tranches, les suivants leurs tranches.

### DLC et patchs

- Chaque installateur est extrait à part ; le fichier `goggame-*.info` (champ
  `rootGameId`) indique s'il s'agit du jeu de base ou d'un DLC.
- Les DLC ont **leur propre installateur et leurs propres disques**
  (`<Jeu> - DLC - Disque N sur M.iso`). Chaque DLC y est un composant que l'on peut
  cocher. L'installateur retrouve le dossier du jeu de base via sa clé de
  désinstallation (même AppId) et prévient si le jeu n'est pas installé.
- Les patchs cochés sont gravés dans un dossier `Patchs\` du dernier disque du jeu
  s'il reste de la place, sinon sur une ISO à part (`<Jeu> - Patchs.iso`). Ils ne
  servent qu'à mettre à jour une installation plus ancienne.

| Format | Tranches par disque | Taille d'une tranche |
|---|---|---|
| CD 700 Mo | 1 | 725 Mo |
| DVD-5 (4,7 Go) | 3 | 1,56 Go |
| DVD-9 (8,5 Go) | 5 | 1,71 Go |
| BD-25 | 12 | 2,08 Go |
| BD-50 | 24 | 2,08 Go |
| BDXL 100 Go | 26 | 3,85 Go (Inno Setup ≥ 6.5.2) |

## Prérequis

- **Python 3.10+**
- **innoextract** ≥ 1.9 : <https://constexpr.org/innoextract/>. Mettez `innoextract.exe`
  dans le PATH, dans un dossier `tools/` à la racine du projet, ou indiquez son
  chemin dans *Paramètres*. Si un installateur GOG très récent est refusé
  (« not a supported Inno Setup installer »), utilisez une version compilée depuis
  la branche `master` du dépôt innoextract.
- **Inno Setup 6** (fournit `ISCC.exe`) : <https://jrsoftware.org/isdl.php>.
  C'est un outil Windows : sous Linux / macOS il faut Wine + Inno Setup installé
  dans Wine. Le format BDXL demande Inno Setup 6.5.2 ou plus récent.
- De l'espace disque : comptez environ **3 fois la taille du jeu** (installateurs +
  extraction + nouvel installateur) plus les ISO. Décochez « Conserver les fichiers
  intermédiaires » pour faire le ménage automatiquement à la fin.

## Installation et lancement (Windows)

```powershell
cd gog-physical
py -m venv .venv
.venv\Scripts\activate
pip install -e .
gog-physical          # interface graphique
# ou : python -m gogphysical
```

## Ligne de commande (optionnelle)

```powershell
gog-physical-cli login                    # connexion (copier-coller de l'adresse finale)
gog-physical-cli library                  # liste des jeux avec leur identifiant
gog-physical-cli build 1207664643 --lang fr --dlc --media dvd5   # --patches pour les patchs
gog-physical-cli repack D:\GOG\witcher3 --media bd25   # installateurs déjà téléchargés
```

L'interface permet aussi d'**importer un dossier d'installateurs** déjà présents sur
le disque (bouton « Importer des installateurs… »).

## Dossier de travail

Par défaut `~\GOGPhysical\<jeu>_<id>\` :

```
installers\   setup_*.exe, *.bin (+ .md5 de vérification)
extracted\    sortie d'innoextract (app\, commonappdata\…)
build\        setup.iss et output\ (setup.exe + tranches)
iso\          <Jeu> - Disque N sur M.iso
project.json  étapes terminées, format choisi
```

## Limites connues

- Le script Inno est reconstruit à partir des fichiers extraits : le code Pascal des
  installateurs GOG d'origine (clés de registre spécifiques, scripts Galaxy) n'est
  pas récupérable. Les jeux GOG fonctionnent en général sans, mais les rares jeux qui
  lisent une clé de registre GOG peuvent demander un ajustement du `.iss`
  (section `[Registry]`).
- Les arguments silencieux des composants (DirectX, Visual C++…) sont déduits du nom
  du fichier ; l'option peut être décochée à l'installation.
- Seuls les installateurs Windows sont gérés (Inno Setup).

## Thème

*Paramètres → Thème* : sombre (par défaut), clair, ou automatique (suit le thème de
Windows). Les palettes sont définies dans `gogphysical/ui/theme.py` (`PALETTES`).

## Langues

L'interface est disponible en français et en anglais ; la langue se choisit dans
*Paramètres* (« Automatique » suit la langue du système). Les textes sont dans
`gogphysical/i18n/locales/` : un fichier JSON par langue (`fr.json`, `en.json`),
avec des clés à plat (`"library.title"`) et des champs `{nom}` remplis par le code.

Pour ajouter une langue : copier `en.json` en `<code>.json` (ex. `de.json`), traduire
les valeurs et renseigner `_meta.name` (« Deutsch »). Elle apparaît alors dans les
paramètres. Un dossier `locales` placé dans `%APPDATA%\GOGPhysical\` est aussi lu
(et prioritaire) pour tester une traduction sans toucher au programme. Une clé absente
est cherchée en anglais puis en français. Le test `tests/test_i18n.py` vérifie que
les fichiers ont les mêmes clés et les mêmes champs.

## Tests

```powershell
pip install -e .[dev]
pytest
```

## Structure

```
gogphysical/
  gog/        auth.py (OAuth), api.py (bibliothèque, détails, downlinks),
              downloader.py (reprise + MD5), checksum.py (XML GOG)
  pipeline/   extract.py (innoextract), gameinfo.py (analyse), iss.py (script),
              media.py (formats et découpage), compiler.py (ISCC), iso.py (pycdlib),
              project.py (enchaînement des étapes)
  i18n/       tr() et locales/*.json (une langue par fichier)
  ui/         app.py, login_page.py, library_page.py, game_page.py, settings_page.py, theme.py
  cli.py
```

La logique de connexion, de manifeste et de vérification s'inspire de
[gogrepoc](https://github.com/Kalanyr/gogrepoc), sans l'appeler.

## Licence

[MIT](LICENSE) © 2026 Arage.
