"""Authentification GOG (OAuth du client Galaxy, comme gogrepoc / lgogdownloader).

L'utilisateur se connecte sur la page officielle auth.gog.com (dans une vue web
intégrée ou dans son navigateur). GOG redirige vers embed.gog.com/on_login_success
avec un paramètre ``code`` que l'on échange contre un jeton d'accès + jeton de
rafraîchissement. Aucun mot de passe ne transite par l'application.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from gogphysical.config import config_dir
from gogphysical.i18n import tr

# Identifiants publics du client GOG Galaxy (repris de gogrepoc).
CLIENT_ID = "46899977096215655"
CLIENT_SECRET = "9d85c43b1482497dbbce61f6e4aa173a433796eeae2ca8c5f6129f2dc4de46d9"
AUTH_URL = "https://auth.gog.com/auth"
TOKEN_URL = "https://auth.gog.com/token"
REDIRECT_URI = "https://embed.gog.com/on_login_success?origin=client"
USER_AGENT = "GOGPhysical/0.1 (+python-requests)"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"


class AuthError(Exception):
    pass


def login_url() -> str:
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "layout": "client2",
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def extract_code(url_or_code: str) -> Optional[str]:
    """Récupère le ``code`` depuis l'URL de redirection (ou accepte un code brut)."""
    text = url_or_code.strip()
    if not text:
        return None
    if "://" not in text and "=" not in text:
        return text
    query = parse_qs(urlparse(text).query)
    codes = query.get("code")
    return codes[0] if codes else None


def is_success_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.path.endswith("/on_login_success") and "code" in parse_qs(parsed.query)


class TokenStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (config_dir() / "token.json")

    def load(self) -> Optional[dict]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def save(self, token: dict) -> None:
        self.path.write_text(json.dumps(token, indent=2), encoding="utf-8")

    def clear(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass


class GogSession:
    """Session HTTP authentifiée avec rafraîchissement automatique du jeton."""

    def __init__(self, store: Optional[TokenStore] = None) -> None:
        self.store = store or TokenStore()
        self.http = requests.Session()
        self.http.headers["User-Agent"] = USER_AGENT
        self.token: Optional[dict] = self.store.load()
        self._lock = threading.Lock()
        if self.token:
            self._apply()

    # -- état -------------------------------------------------------------
    @property
    def logged_in(self) -> bool:
        return bool(self.token and self.token.get("refresh_token"))

    def _apply(self) -> None:
        assert self.token
        self.http.headers["Authorization"] = "Bearer " + self.token["access_token"]

    def _store(self, data: dict) -> None:
        data["expiry"] = time.time() + int(data.get("expires_in", 3600))
        self.token = data
        self.store.save(data)
        self._apply()

    # -- échanges OAuth ----------------------------------------------------
    def login_with_code(self, code: str) -> None:
        r = requests.get(
            TOKEN_URL,
            params={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
            },
            headers={"User-Agent": USER_AGENT},
            timeout=30,
        )
        if r.status_code != 200:
            raise AuthError(tr("err.auth_exchange", code=r.status_code, text=r.text[:200]))
        self._store(r.json())

    def refresh(self, force: bool = False) -> None:
        with self._lock:
            if not self.token:
                raise AuthError(tr("err.not_logged_in"))
            if not force and time.time() + 300 < self.token.get("expiry", 0):
                return
            r = requests.get(
                TOKEN_URL,
                params={
                    "client_id": CLIENT_ID,
                    "client_secret": CLIENT_SECRET,
                    "grant_type": "refresh_token",
                    "refresh_token": self.token["refresh_token"],
                },
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )
            if r.status_code != 200:
                raise AuthError(tr("err.session_expired"))
            self._store(r.json())

    def logout(self) -> None:
        self.token = None
        self.store.clear()
        self.http.headers.pop("Authorization", None)

    # -- requêtes ----------------------------------------------------------
    def get(self, url: str, **kwargs) -> requests.Response:
        self.refresh()
        kwargs.setdefault("timeout", 60)
        r = self.http.get(url, **kwargs)
        if r.status_code == 401:
            self.refresh(force=True)
            r = self.http.get(url, **kwargs)
        return r
