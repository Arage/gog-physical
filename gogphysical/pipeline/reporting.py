"""Interface de suivi (journal, progression, annulation) partagée par le pipeline et l'UI."""
from __future__ import annotations

import threading
from typing import Callable, Optional


class Cancelled(Exception):
    """Levée quand l'utilisateur annule une opération."""


class Reporter:
    """Reçoit les messages du pipeline. L'UI branche ses signaux Qt dessus ;
    la CLI affiche sur la console."""

    def __init__(
        self,
        on_log: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[int, int, str], None]] = None,
    ) -> None:
        self._on_log = on_log
        self._on_progress = on_progress
        self._cancel = threading.Event()

    def log(self, message: str) -> None:
        if self._on_log:
            self._on_log(message)

    def progress(self, done: int, total: int, label: str = "") -> None:
        if self._on_progress:
            self._on_progress(done, total, label)

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled()


class ConsoleReporter(Reporter):
    def __init__(self) -> None:
        self._last = -1
        super().__init__(on_log=lambda m: print(m, flush=True), on_progress=self._print_progress)

    def _print_progress(self, done: int, total: int, label: str) -> None:
        if total <= 0:
            return
        pct = int(done * 100 / total)
        if pct != self._last:
            self._last = pct
            print(f"\r  {label} {pct:3d}%", end="" if pct < 100 else "\n", flush=True)
