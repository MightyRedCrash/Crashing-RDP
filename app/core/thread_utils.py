"""Non-blocking QThread retirement helper preventing GUI freezes and QThread destruction crashes."""

from __future__ import annotations

from typing import Optional
import warnings

from PySide6.QtCore import QThread

_RETIRING_WORKERS: set[QThread] = set()


def _cleanup_retired(worker: QThread) -> None:
    _RETIRING_WORKERS.discard(worker)
    try:
        worker.deleteLater()
    except RuntimeError:
        pass


def retire_worker(worker: Optional[QThread], *signals) -> None:
    """Stops a QThread worker without blocking the GUI thread and safely schedules cleanup on finish."""
    if worker is None:
        return

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        for sig in (*signals, worker.finished):
            try:
                sig.disconnect()
            except Exception:
                pass

    if hasattr(worker, "stop"):
        try:
            worker.stop()
        except Exception:
            pass

    try:
        worker.setParent(None)
    except RuntimeError:
        return

    # Register before checking isRunning() so a thread finishing mid-call cannot miss cleanup
    _RETIRING_WORKERS.add(worker)
    try:
        worker.finished.connect(lambda w=worker: _cleanup_retired(w))
        if not worker.isRunning():
            _cleanup_retired(worker)
    except RuntimeError:
        _RETIRING_WORKERS.discard(worker)


def active_retiring_count() -> int:
    """Returns the number of background workers currently winding down."""
    for w in list(_RETIRING_WORKERS):
        try:
            if not w.isRunning():
                _cleanup_retired(w)
        except RuntimeError:
            _RETIRING_WORKERS.discard(w)
    return len(_RETIRING_WORKERS)


def wait_retired_workers(timeout_ms_each: int = 400) -> None:
    """Best-effort drain called after the main window closes and Qt event loop exits."""
    for w in list(_RETIRING_WORKERS):
        try:
            if w.isRunning():
                w.wait(timeout_ms_each)
        except RuntimeError:
            pass
        _RETIRING_WORKERS.discard(w)
