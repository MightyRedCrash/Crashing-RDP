"""Portable path helpers supporting Windows, Linux, macOS, source, and PyInstaller builds."""

from __future__ import annotations

import os
from pathlib import Path
import sys


def resource_path(*parts: str) -> Path:
    """Returns path to bundled read-only resources (works in source and PyInstaller _MEIPASS)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).resolve().parents[2]
    return base.joinpath(*parts)


def _fallback_user_data_dir() -> Path:
    """Writable fallback if app bundle is launched from a read-only mount or /Applications."""
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support" / "Crashing-RDP"
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local")) / "Crashing-RDP"
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base = (Path(xdg) if xdg else (home / ".local" / "share")) / "Crashing-RDP"
    base.mkdir(parents=True, exist_ok=True)
    return base


def app_data_dir() -> Path:
    """Returns persistent portable data/ folder next to executable/project, with writable fallback."""
    override = os.environ.get("CRDP_DATA_DIR", "").strip()
    if override:
        data_dir = Path(override).expanduser()
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            return data_dir
        except OSError:
            return _fallback_user_data_dir()

    if getattr(sys, "frozen", False):
        exe_parent = Path(sys.executable).resolve().parent
        # On macOS PyInstaller .app, store portable data next to the .app bundle when writable
        if sys.platform == "darwin" and exe_parent.name == "MacOS" and exe_parent.parent.name == "Contents":
            base = exe_parent.parent.parent.parent
        else:
            base = exe_parent
    else:
        base = Path(__file__).resolve().parents[2]

    data_dir = base / "data"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        # Verify writability (macOS App Translocation or read-only mounts)
        probe = data_dir / ".write_probe"
        probe.write_bytes(b"")
        probe.unlink(missing_ok=True)
        return data_dir
    except OSError:
        return _fallback_user_data_dir()
