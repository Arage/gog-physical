"""Petits composants réutilisables."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None, margins: int = 18, spacing: int = 10) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(margins, margins, margins, margins)
        self.body.setSpacing(spacing)


def human_size(n: int) -> str:
    if n <= 0:
        return "?"
    from gogphysical.i18n import tr
    units = tr("units.sizes").split(",")
    sep = tr("units.decimal")
    for i, unit in enumerate(units):
        if n < 1024 or i == len(units) - 1:
            return f"{n:.1f} {unit}".replace(".", sep) if i else f"{n} {unit}"
        n /= 1024
    return str(n)


def center(widget: QWidget) -> QWidget:
    wrap = QWidget()
    lay = QVBoxLayout(wrap)
    lay.addStretch(1)
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(widget)
    row.addStretch(1)
    lay.addLayout(row)
    lay.addStretch(2)
    return wrap
