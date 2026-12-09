"""Crashing-RDP — Modern Antigravity-inspired RDP Manager, Diagnostics & Monitor."""

from __future__ import annotations

import ctypes
import sys

from app.qt_compat import install_qt_compat

USING_PYSIDE2 = install_qt_compat()

from PySide6 import QtCore  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core.settings import AppSettings
from app.core.storage import ConnectionStore
from app.core.thread_utils import wait_retired_workers
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme, build_app_icon

_IS_WINDOWS = sys.platform == "win32"


def _set_windows_app_id() -> None:
    if not _IS_WINDOWS:
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CrashingRDP.Desktop.App.2")
    except Exception:
        pass


def main() -> int:
    _set_windows_app_id()
    if USING_PYSIDE2:
        try:
            QApplication.setAttribute(Qt.ApplicationAttribute.AA_EnableHighDpiScaling, True)
            QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
        except Exception:
            pass
    else:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

    app = QApplication(sys.argv)
    app.setApplicationName("Crashing-RDP")
    app.setOrganizationName("Crashing-RDP")
    if sys.platform.startswith("linux"):
        app.setDesktopFileName("crashing-rdp")
    app.setWindowIcon(build_app_icon())

    settings = AppSettings()
    apply_theme(app, settings.theme, settings.accent)
    app.setWindowIcon(build_app_icon())

    store = ConnectionStore()
    window = MainWindow(store, settings=settings)
    if window._restore_maximized:
        window.showMaximized()
    else:
        window.show()
    window._apply_themed_window_icon()
    code = app.exec()
    wait_retired_workers(400)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
