"""Accès à la bibliothèque GOG : liste des jeux, détails, liens de téléchargement.

Points d'entrée repris de gogrepoc :
- www.gog.com/account/getFilteredProducts  -> liste paginée des jeux possédés
- www.gog.com/account/gameDetails/<id>.json -> installateurs par langue/OS + DLC
- api.gog.com/products/<id>?expand=downloads,expanded_dlcs -> liens "downlink"
  qui donnent l'URL du XML de sommes MD5 (fichier entier + par morceaux).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse

from gogphysical.gog.auth import GogSession

GOG_HOME = "https://www.gog.com"
GOG_API = "https://api.gog.com"

# Codes courts -> noms de langue tels que renvoyés par gameDetails (cf. LANG_TABLE de gogrepoc)
LANG_TABLE = {
    "en": "English", "bl": "български",
    "ru": "русский", "gk": "Ελληνικά",
    "sb": "Српска", "ar": "العربية",
    "br": "Portugu\xeas do Brasil", "jp": "日本語", "ko": "한국어",
    "fr": "fran\xe7ais", "cn": "中文(简体)", "cz": "česk\xfd",
    "hu": "magyar", "pt": "portugu\xeas", "tr": "T\xfcrk\xe7e", "sk": "slovensk\xfd",
    "nl": "nederlands", "ro": "rom\xe2nă", "es": "espa\xf1ol", "pl": "polski",
    "it": "italiano", "de": "Deutsch", "da": "Dansk", "sv": "svenska", "fi": "Suomi",
    "no": "norsk", "uk": "українська",
}


@dataclass
class LibraryGame:
    id: int
    title: str
    slug: str = ""
    image_url: str = ""
    windows: bool = True
    category: str = ""

    @property
    def thumbnail_url(self) -> str:
        if not self.image_url:
            return ""
        url = self.image_url
        if url.startswith("//"):
            url = "https:" + url
        return url + "_196.jpg"

    @property
    def cover_urls(self) -> list[str]:
        """Image du jeu en grand (2x), puis la miniature en secours."""
        if not self.image_url:
            return []
        url = "https:" + self.image_url if self.image_url.startswith("//") else self.image_url
        return [url + "_392.jpg", url + "_196.jpg"]


@dataclass
class DownloadFile:
    """Une pièce d'installateur hors ligne (setup_*.exe ou *.bin)."""
    product_id: int
    product_title: str
    is_dlc: bool
    language: str
    os: str
    description: str
    version: str
    size_text: str
    manual_url: str
    filename: str = ""          # connu après résolution de la redirection
    size: int = 0
    md5: str = ""

    @property
    def href(self) -> str:
        return GOG_HOME + self.manual_url

    @property
    def is_patch(self) -> bool:
        """Patch de mise à jour (id du type « en1patch0 »), inutile pour une installation neuve."""
        fid = self.key[1].lower()
        return "patch" in fid or self.filename.lower().startswith("patch_")

    @property
    def key(self) -> tuple[str, str]:
        """(slug, id du fichier) tel qu'il apparaît dans manualUrl."""
        parts = urlparse(self.manual_url).path.rstrip("/").split("/")
        return (parts[-2], parts[-1]) if len(parts) >= 2 else ("", "")

    def to_dict(self) -> dict:
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d: dict) -> "DownloadFile":
        return cls(**d)


@dataclass
class ProductDownloads:
    """Installateurs d'un produit (jeu de base ou DLC), regroupés par langue."""
    id: int
    title: str
    is_dlc: bool
    by_language: dict[str, list[DownloadFile]] = field(default_factory=dict)


@dataclass
class GameDetails:
    id: int
    title: str
    background_url: str
    base: ProductDownloads
    dlcs: list[ProductDownloads]
    changelog: str = ""

    @property
    def languages(self) -> list[str]:
        return list(self.base.by_language.keys())


def _parse_size(text: str) -> int:
    m = re.match(r"\s*([\d.,]+)\s*(KB|MB|GB|TB)", text or "", re.I)
    if not m:
        return 0
    value = float(m.group(1).replace(",", "."))
    mult = {"KB": 1 << 10, "MB": 1 << 20, "GB": 1 << 30, "TB": 1 << 40}[m.group(2).upper()]
    return int(value * mult)



def _parse_downloads(raw, product_id: int, title: str, is_dlc: bool, os_name: str) -> ProductDownloads:
    prod = ProductDownloads(id=product_id, title=title, is_dlc=is_dlc)
    for entry in raw or []:
        if not isinstance(entry, list) or len(entry) != 2:
            continue
        language, per_os = entry
        files = []
        for item in (per_os or {}).get(os_name, []) or []:
            if not item.get("manualUrl"):
                continue
            files.append(
                DownloadFile(
                    product_id=product_id,
                    product_title=title,
                    is_dlc=is_dlc,
                    language=language,
                    os=os_name,
                    description=item.get("name", ""),
                    version=str(item.get("version") or ""),
                    size_text=str(item.get("size", "")),
                    manual_url=item["manualUrl"],
                    size=_parse_size(str(item.get("size", ""))),
                )
            )
        if files:
            prod.by_language[language] = files
    return prod


class GogApi:
    def __init__(self, session: GogSession) -> None:
        self.session = session

    # -- bibliothèque --------------------------------------------------------
    def library(self) -> list[LibraryGame]:
        games: list[LibraryGame] = []
        page, total = 1, 1
        while page <= total:
            r = self.session.get(
                GOG_HOME + "/account/getFilteredProducts",
                params={"mediaType": 1, "sortBy": "title", "page": page},
            )
            r.raise_for_status()
            data = r.json()
            total = int(data.get("totalPages") or 1)
            for p in data.get("products", []):
                works = p.get("worksOn") or {}
                games.append(
                    LibraryGame(
                        id=int(p["id"]),
                        title=p.get("title", str(p["id"])),
                        slug=p.get("slug", ""),
                        image_url=p.get("image", ""),
                        windows=bool(works.get("Windows", True)),
                        category=p.get("category", ""),
                    )
                )
            page += 1
        games.sort(key=lambda g: g.title.lower())
        return games

    # -- détails -------------------------------------------------------------
    def game_details(self, game_id: int, os_name: str = "windows") -> GameDetails:
        r = self.session.get(f"{GOG_HOME}/account/gameDetails/{game_id}.json")
        r.raise_for_status()
        data = r.json()
        title = data.get("title", str(game_id))
        base = _parse_downloads(data.get("downloads"), game_id, title, False, os_name)
        dlcs: list[ProductDownloads] = []
        # gameDetails ne donne pas l'id des DLC : on le retrouve via l'API produits si possible.
        dlc_ids = self._dlc_ids(game_id)
        for dlc in data.get("dlcs") or []:
            dtitle = dlc.get("title", "DLC")
            did = dlc_ids.get(dtitle.lower(), game_id)
            prod = _parse_downloads(dlc.get("downloads"), did, dtitle, True, os_name)
            if prod.by_language:
                dlcs.append(prod)
        bg = data.get("backgroundImage") or ""
        if bg.startswith("//"):
            bg = "https:" + bg
        return GameDetails(
            id=game_id, title=title, background_url=bg, base=base, dlcs=dlcs,
            changelog=data.get("changelog") or "",
        )

    def _product(self, product_id: int) -> dict:
        r = self.session.get(
            f"{GOG_API}/products/{product_id}", params={"expand": "downloads,expanded_dlcs", "locale": "en-US"}
        )
        r.raise_for_status()
        return r.json()

    def _dlc_ids(self, product_id: int) -> dict[str, int]:
        try:
            data = self._product(product_id)
        except Exception:
            return {}
        return {d.get("title", "").lower(): int(d["id"]) for d in data.get("expanded_dlcs") or [] if "id" in d}

    def downlinks(self, product_id: int) -> dict[tuple[str, str], str]:
        """(slug, id fichier) -> URL api.gog.com/.../downlink/... (cf. gogrepoc)."""
        links: dict[tuple[str, str], str] = {}

        def add(prod: dict) -> None:
            slug = prod.get("slug")
            downloads = prod.get("downloads") or {}
            for cat in ("installers", "patches", "language_packs", "bonus_content"):
                for group in downloads.get(cat) or []:
                    for f in group.get("files") or []:
                        link = f.get("downlink")
                        if link and slug:
                            fid = urlparse(link).path.rstrip("/").split("/")[-1]
                            links[(slug, fid)] = link
            for dlc in prod.get("expanded_dlcs") or []:
                add(dlc)

        try:
            add(self._product(product_id))
        except Exception:
            pass
        return links

    def checksum_xml(self, downlink: Optional[str]) -> Optional[bytes]:
        if not downlink:
            return None
        r = self.session.get(downlink)
        if r.status_code != 200:
            return None
        url = (r.json() or {}).get("checksum")
        if not url:
            return None
        x = self.session.get(url)
        return x.content if x.status_code == 200 else None
