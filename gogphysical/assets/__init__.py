"""Ressources graphiques (logo, icônes)."""
from pathlib import Path

ASSETS = Path(__file__).resolve().parent


def asset(name: str) -> str:
    return str(ASSETS / name)
