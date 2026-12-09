"""Crashing-RDP — Modern Antigravity-inspired RDP Manager, Diagnostics & Monitor."""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.core.paths import resource_path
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


def _apply_native_win32_icon(window: MainWindow) -> None:
    """Applies the multi-res .ico directly to the Win32 HWND for crisp Taskbar & Alt+Tab display."""
    if not _IS_WINDOWS:
        return
    ico = resource_path("app", "assets", "crashing_rdp.ico")
    if not ico.exists():
        return
    try:
        hwnd = int(window.winId())
        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        hicon_big = user32.LoadImageW(None, str(ico), IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        hicon_small = user32.LoadImageW(None, str(ico), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, 1, hicon_big)
        if hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, 0, hicon_small)
    except Exception:
        pass


def _apply_dark_palette(app: QApplication) -> None:
    """Backwards-compatible helper applying default dark theme."""
    apply_theme(app, "dark", "blue")


def main() -> int:
    _set_windows_app_id()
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
    window.show()
    window._apply_themed_window_icon()
    code = app.exec()
    wait_retired_workers(400)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
