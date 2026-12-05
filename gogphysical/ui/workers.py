"""Exécution des tâches longues hors du thread de l'interface."""
from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from gogphysical.pipeline.reporting import Cancelled, Reporter


class Task(QThread):
    log = Signal(str)
    progress = Signal(int, int, str)  # fait, total (0 = indéterminé), libellé
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, fn: Callable[[Reporter], Any], parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        # Les signaux Qt sont sûrs entre threads : le Reporter les émet depuis le worker.
        self.reporter = Reporter(on_log=self.log.emit, on_progress=self._emit_progress)

    def _emit_progress(self, done: int, total: int, label: str) -> None:
        # QProgressBar travaille en int 32 bits : on ramène en pour mille.
        if total > 0:
            self.progress.emit(int(done * 1000 / total), 1000, label)
        else:
            self.progress.emit(0, 0, label)

    def cancel(self) -> None:
        self.reporter.cancel()

    def run(self) -> None:
        try:
            result = self._fn(self.reporter)
        except Cancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - remonté à l'UI
            self.log.emit(traceback.format_exc())
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.succeeded.emit(result)


def run_task(parent, fn, on_success=None, on_error=None, keep: list | None = None) -> Task:
    """Lance ``fn(reporter)`` en arrière-plan et branche les callbacks."""
    t = Task(fn, parent)
    if on_success:
        t.succeeded.connect(on_success)
    if on_error:
        t.failed.connect(on_error)
    if keep is not None:
        keep.append(t)
        t.finished.connect(lambda: keep.remove(t) if t in keep else None)
    t.start()
    return t
