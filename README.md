<p align="center"><img src="gogphysical/assets/logo.png" alt="GOG Physical" width="220"></p>

<p align="center"><b>English</b> · <a href="README.fr.md">Français</a></p>

# GOG Physical

A desktop application (Python + PySide6, flat dark or light theme) that turns the
**offline installers** from your GOG library into **DVD or Blu-ray ISO images**.
For large games, installation starts from disc 1 and asks for the next discs as
it goes: nothing to copy or assemble by hand.

## How it works

1. **GOG sign-in**: GOG's official page (built-in web view or your browser).
   The application never sees your password: it receives an OAuth token,
   stored in `%APPDATA%\GOGPhysical\token.json`.
2. **Library**: your games, with cover art and search.
3. **Download**: `setup_*.exe` + every `.bin` for the chosen language, the
   selected DLC and, if you tick them, the patches (`patch_*.exe`, unticked by
   default). Downloads resume automatically and are verified against the MD5
   checksums published by GOG; if a file is damaged, only the bad chunks are
   downloaded again.
4. **Extraction** with `innoextract --gog` (base game, then DLC, into the same folder).
5. **New Inno Setup script** (`build/setup.iss`): game files, shortcuts read from
   `goggame-*.info`, icon, detected DirectX / Visual C++ redistributables and, above
   all, **multi-disc spanning** (`DiskSpanning`, `SlicesPerDisk`, `DiskSliceSize`)
   computed for the chosen format.
6. **Compilation** with `ISCC.exe`: `setup.exe` + `setup-1a.bin`, `setup-1b.bin`, `setup-2a.bin`…
7. **One ISO per disc** (ISO 9660 + Joliet + UDF): disc 1 holds `setup.exe`,
   `autorun.inf` and its slices, the following discs hold their own slices.

### DLC and patches

- Each installer is extracted separately; the `goggame-*.info` file (`rootGameId`
  field) tells whether it is the base game or a DLC.
- DLC get **their own installer and their own discs**
  (`<Game> - DLC - Disque N sur M.iso`). Each DLC is a component that can be
  ticked. The installer finds the base game's folder through its uninstall key
  (same AppId) and warns if the game is not installed.
- Selected patches are written to a `Patchs\` folder on the game's last disc if
  there is room left, otherwise to a separate ISO (`<Game> - Patchs.iso`). They are
  only needed to update an older installation.

| Format | Slices per disc | Slice size |
|---|---|---|
| CD 700 MB | 1 | 725 MB |
| DVD-5 (4.7 GB) | 3 | 1.56 GB |
| DVD-9 (8.5 GB) | 5 | 1.71 GB |
| BD-25 | 12 | 2.08 GB |
| BD-50 | 24 | 2.08 GB |
| BDXL 100 GB | 26 | 3.85 GB (Inno Setup ≥ 6.5.2) |

## Requirements

- **Python 3.10+**
- **innoextract** ≥ 1.9: <https://constexpr.org/innoextract/>. Put `innoextract.exe`
  in the PATH, in a `tools/` folder at the project root, or set its path in
  *Settings*. If a very recent GOG installer is rejected
  ("not a supported Inno Setup installer"), use a build from the `master` branch
  of the innoextract repository.
- **Inno Setup 6** (provides `ISCC.exe`): <https://jrsoftware.org/isdl.php>.
  It is a Windows tool: on Linux / macOS you need Wine + Inno Setup installed
  inside Wine. The BDXL format requires Inno Setup 6.5.2 or newer.
- Disk space: plan for about **3 times the size of the game** (installers +
  extraction + new installer) plus the ISOs. Untick "Keep intermediate files" to
  clean up automatically at the end.

## Installation and launch (Windows)

```powershell
cd gog-physical
py -m venv .venv
.venv\Scripts\activate
pip install -e .
gog-physical          # graphical interface
# or: python -m gogphysical
```

## Command line (optional)

```powershell
gog-physical-cli login                    # sign in (paste the final address)
gog-physical-cli library                  # list games with their ID
gog-physical-cli build 1207664643 --lang fr --dlc --media dvd5   # --patches for patches
gog-physical-cli repack D:\GOG\witcher3 --media bd25   # installers already downloaded
```

The interface can also **import a folder of installers** already on disk
("Import installers…" button).

## Working folder

By default `~\GOGPhysical\<game>_<id>\`:

```
installers\   setup_*.exe, *.bin (+ .md5 for verification)
extracted\    innoextract output (app\, commonappdata\…)
build\        setup.iss and output\ (setup.exe + slices)
iso\          <Game> - Disque N sur M.iso
project.json  completed steps, chosen format
```

## Known limitations

- The Inno script is rebuilt from the extracted files: the Pascal code of the
  original GOG installers (specific registry keys, Galaxy scripts) cannot be
  recovered. GOG games generally work without it, but the rare games that read a
  GOG registry key may need an adjustment to the `.iss` (`[Registry]` section).
- Silent arguments for redistributables (DirectX, Visual C++…) are inferred from
  the file name; the option can be unticked during installation.
- Only Windows installers (Inno Setup) are supported.

## Theme

*Settings → Theme*: dark (default), light, or automatic (follows the Windows
theme). The palettes are defined in `gogphysical/ui/theme.py` (`PALETTES`).

## Languages

The interface is available in English and French; the language is chosen in
*Settings* ("Automatic" follows the system language). The strings live in
`gogphysical/i18n/locales/`: one JSON file per language (`fr.json`, `en.json`),
with flat keys (`"library.title"`) and `{name}` fields filled in by the code.

To add a language: copy `en.json` to `<code>.json` (e.g. `de.json`), translate the
values and set `_meta.name` ("Deutsch"). It then shows up in the settings. A
`locales` folder placed in `%APPDATA%\GOGPhysical\` is also read (and takes
precedence), to test a translation without touching the program. A missing key is
looked up in English, then in French. The `tests/test_i18n.py` test checks that the
files have the same keys and the same fields.

## Tests

```powershell
pip install -e .[dev]
pytest
```

## Structure

```
gogphysical/
  gog/        auth.py (OAuth), api.py (library, details, downlinks),
              downloader.py (resume + MD5), checksum.py (GOG XML)
  pipeline/   extract.py (innoextract), gameinfo.py (analysis), iss.py (script),
              media.py (formats and spanning), compiler.py (ISCC), iso.py (pycdlib),
              project.py (step orchestration)
  i18n/       tr() and locales/*.json (one language per file)
  ui/         app.py, login_page.py, library_page.py, game_page.py, settings_page.py, theme.py
  cli.py
```

The sign-in, manifest and verification logic is inspired by
[gogrepoc](https://github.com/Kalanyr/gogrepoc), without calling it.

## License

[MIT](LICENSE) © 2026 Arage.
