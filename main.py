"""Crashing-RDP — Modern Antigravity-inspired RDP Manager, Diagnostics & Monitor."""

from __future__ import annotations

import ctypes
import logging
from logging.handlers import RotatingFileHandler
import sys
import threading

from app.qt_compat import install_qt_compat

USING_PYSIDE2 = install_qt_compat()

from PySide6 import QtCore  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core.i18n import set_language
from app.core.paths import app_data_dir
from app.core.rdp_file_parser import parse_cli_rdp_target
from app.core.settings import AppSettings
from app.core.storage import ConnectionStore
from app.core.thread_utils import wait_retired_workers
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme, build_app_icon

_IS_WINDOWS = sys.platform == "win32"


def _install_diagnostic_logger() -> logging.Logger:
    """Captures unhandled Python/Qt exceptions to data/crashing_rdp_errors.log (256 KB max)."""
    logger = logging.getLogger("crashing_rdp")
    if logger.handlers:
        return logger
    logger.setLevel(logging.WARNING)
    try:
        log_dir = app_data_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "crashing_rdp_errors.log",
            maxBytes=262_144,
            backupCount=1,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    except Exception:
        return logger

    orig_excepthook = sys.excepthook

    def _sys_hook(exc_type, exc_val, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            orig_excepthook(exc_type, exc_val, exc_tb)
            return
        logger.error("Unhandled exception", exc_info=(exc_type, exc_val, exc_tb))
        orig_excepthook(exc_type, exc_val, exc_tb)

    sys.excepthook = _sys_hook

    if hasattr(threading, "excepthook"):
        orig_th_hook = threading.excepthook

        def _th_hook(args) -> None:
            logger.error(
                "Unhandled thread exception (%s)",
                getattr(args.thread, "name", "?"),
                exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
            )
            orig_th_hook(args)

        threading.excepthook = _th_hook

    def _qt_msg_handler(mode, _ctx, message) -> None:
        if mode in (
            QtCore.QtMsgType.QtCriticalMsg,
            QtCore.QtMsgType.QtFatalMsg,
            QtCore.QtMsgType.QtWarningMsg,
        ):
            msg_low = str(message).lower()
            if "fromiccprofile" in msg_low or "obtain clipboard" in msg_low:
                return
            logger.warning("Qt[%s]: %s", getattr(mode, "name", mode), message)

    try:
        QtCore.qInstallMessageHandler(_qt_msg_handler)
    except Exception:
        pass
    return logger


def _set_windows_app_id() -> None:
    if not _IS_WINDOWS:
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CrashingRDP.Desktop.App.2")
    except Exception:
        pass


def main() -> int:
    _set_windows_app_id()
    _install_diagnostic_logger()
    if USING_PYSIDE2:
        try:
            QApplication.setAttribute(Qt.ApplicationAttribute.AA_EnableHighDpiScaling, True)
            QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
        except Exception:
            pass
    else:
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings, True)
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
    set_language(settings.language)
    apply_theme(app, settings.theme, settings.accent)
    app.setWindowIcon(build_app_icon())

    store = ConnectionStore()
    initial_rdp_conn = parse_cli_rdp_target(sys.argv)
    window = MainWindow(store, settings=settings, initial_rdp_conn=initial_rdp_conn)
    if window._restore_maximized:
        window.showMaximized()
    else:
        window.show()
    window._apply_themed_window_icon()
    code = app.exec()
    wait_retired_workers(800)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
