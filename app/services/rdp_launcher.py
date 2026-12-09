"""Cross-platform RDP launcher (Windows mstsc.exe, Linux FreeRDP/Remmina, macOS FreeRDP/Windows App)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Optional

from app.core.models import ServerConnection

_IS_WINDOWS = sys.platform == "win32"
_IS_MACOS = sys.platform == "darwin"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if _IS_WINDOWS else 0


@dataclass
class ActiveMstscSession:
    server_id: str
    conn: ServerConnection
    process: subprocess.Popen
    rdp_file: Optional[Path]
    started_at: datetime
    hwnd: int = 0
    cleanup_cmdkey: bool = False


def split_rdp_user(conn: ServerConnection) -> tuple[str, str]:
    """Splits DOMAIN\\user or user@domain into (domain, username)."""
    raw = (conn.full_username or "").strip()
    if "\\" in raw:
        dom, usr = raw.split("\\", 1)
        return dom.strip(), usr.strip()
    if "@" in raw:
        return "", raw
    return (conn.domain or "").strip(), raw


def _find_unix_binary(names: tuple[str, ...]) -> Optional[str]:
    """Searches PATH plus standard Homebrew/Linux binary directories."""
    extra_dirs = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/snap/bin"]
    for name in names:
        found = shutil.which(name)
        if found:
            return found
        for d in extra_dirs:
            cand = Path(d) / name
            if cand.exists() and os.access(cand, os.X_OK):
                return str(cand)
    return None


def _find_macos_rdp_app() -> Optional[str]:
    """Finds Microsoft Windows App or legacy Microsoft Remote Desktop on macOS."""
    candidates = [
        Path("/Applications/Windows App.app"),
        Path.home() / "Applications" / "Windows App.app",
        Path("/Applications/Microsoft Remote Desktop.app"),
        Path.home() / "Applications" / "Microsoft Remote Desktop.app",
    ]
    for app in candidates:
        if app.exists():
            return str(app)
    return None


def detect_unix_rdp_client(prefer_embeddable: bool = True) -> tuple[str, str]:
    """Detects the best installed RDP client on Linux or macOS.

    Returns (kind, path):
      - ('xfreerdp', '/usr/bin/xfreerdp3')     -> supports /parent-window: on X11/XWayland
      - ('sdl-freerdp', '/opt/homebrew/bin/sdl-freerdp3')
      - ('wlfreerdp', '/usr/bin/wlfreerdp')
      - ('macos-app', '/Applications/Windows App.app')
      - ('remmina', '/usr/bin/remmina')
      - ('rdesktop', '/usr/bin/rdesktop')
      - ('none', '')
    """
    if _IS_MACOS:
        # On macOS, prefer native FreeRDP (auto-auth + dynamic resolution + process lifecycle)
        # or Microsoft Windows App / Microsoft Remote Desktop.
        sdl = _find_unix_binary(("sdl-freerdp3", "sdl-freerdp"))
        if sdl:
            return "sdl-freerdp", sdl
        app = _find_macos_rdp_app()
        if app:
            return "macos-app", app
        xfr = _find_unix_binary(("xfreerdp3", "xfreerdp"))
        if xfr:
            return "xfreerdp", xfr
        return "none", ""

    # Linux
    if prefer_embeddable:
        xfr = _find_unix_binary(("xfreerdp3", "xfreerdp"))
        if xfr:
            return "xfreerdp", xfr
    sdl = _find_unix_binary(("sdl-freerdp3", "sdl-freerdp"))
    if sdl:
        return "sdl-freerdp", sdl
    wl = _find_unix_binary(("wlfreerdp3", "wlfreerdp"))
    if wl:
        return "wlfreerdp", wl
    xfr = _find_unix_binary(("xfreerdp3", "xfreerdp"))
    if xfr:
        return "xfreerdp", xfr
    remmina = _find_unix_binary(("remmina",))
    if remmina:
        return "remmina", remmina
    rdesktop = _find_unix_binary(("rdesktop",))
    if rdesktop:
        return "rdesktop", rdesktop
    return "none", ""


def _freerdp_scale(dpr: float) -> int:
    """FreeRDP /scale: accepts 100, 140, or 180."""
    pct = int(round(max(1.0, dpr) * 100))
    return min((100, 140, 180), key=lambda v: abs(v - pct))


def build_freerdp_command(
    binary: str,
    conn: ServerConnection,
    width: int = 1280,
    height: int = 760,
    dpr: float = 1.0,
    parent_wid: int = 0,
    fullscreen: bool = False,
) -> list[str]:
    """Builds FreeRDP 2.x / 3.x CLI arguments with dynamic resolution, clipboard & credentials."""
    host = conn.host.strip()
    port = int(conn.port or 3389)
    domain, username = split_rdp_user(conn)

    w = max(640, (int(width) // 2) * 2)
    h = max(480, (int(height) // 2) * 2)

    cmd = [
        binary,
        f"/v:{host}:{port}" if port != 3389 else f"/v:{host}",
        "/cert:ignore",
        "/dynamic-resolution",
        "+auto-reconnect",
        f"/t:Crashing-RDP - {conn.name or host}",
    ]
    if username:
        cmd.append(f"/u:{username}")
    if domain:
        cmd.append(f"/d:{domain}")
    if conn.password:
        cmd.append(f"/p:{conn.password}")

    if conn.redirect_clipboard:
        cmd.append("+clipboard")
    if conn.redirect_drives:
        cmd.append("+home-drive")

    if fullscreen:
        cmd.append("/f")
    else:
        cmd.extend([f"/w:{w}", f"/h:{h}"])
        if parent_wid > 0 and "xfreerdp" in Path(binary).name.lower():
            cmd.extend([f"/parent-window:{parent_wid}", "-decorations"])

    scale = _freerdp_scale(dpr)
    if scale > 100:
        cmd.append(f"/scale:{scale}")

    return cmd


def write_rdp_file(
    conn: ServerConnection,
    embedded: bool = False,
    width: int = 1280,
    height: int = 760,
) -> Path:
    """Writes a standard .rdp connection file (Windows mstsc.exe, macOS Windows App, Remmina)."""
    host = conn.host.strip()
    port = int(conn.port or 3389)
    address = f"{host}:{port}" if port != 3389 else host
    user = conn.full_username.strip()
    has_creds = bool(user and conn.password)

    w = max(800, (int(width) // 2) * 2)
    h = max(600, (int(height) // 2) * 2)

    lines = [
        "screen mode id:i:1" if embedded else "screen mode id:i:2",
        "use multimon:i:0",
        f"desktopwidth:i:{w}",
        f"desktopheight:i:{h}",
        "session bpp:i:32",
        f"full address:s:{address}",
        "compression:i:1",
        "keyboardhook:i:2",
        "audiocapturemode:i:0",
        "videoplaybackmode:i:1",
        "connection type:i:7",
        "networkautodetect:i:1",
        "bandwidthautodetect:i:1",
        "displayconnectionbar:i:0" if embedded else "displayconnectionbar:i:1",
        "enableworkspacereconnect:i:0",
        "disable wallpaper:i:0",
        "allow font smoothing:i:1",
        "allow desktop composition:i:1",
        "redirectclipboard:i:1" if conn.redirect_clipboard else "redirectclipboard:i:0",
        "redirectprinters:i:0",
        "redirectcomports:i:0",
        "redirectsmartcards:i:1",
        "drivestoredirect:s:*" if conn.redirect_drives else "drivestoredirect:s:",
        "autoreconnection enabled:i:1",
        "authentication level:i:2",
        "prompt for credentials:i:0" if (has_creds and _IS_WINDOWS) else "prompt for credentials:i:1",
        "negotiate security layer:i:1",
        "enablecredsspsupport:i:1",
        "smart sizing:i:1",
        "dynamic resolution:i:1",
    ]
    if user:
        lines.append(f"username:s:{user}")

    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".rdp", prefix=f"crdp_{conn.id}_", delete=False, encoding="utf-8"
    )
    tmp.write("\r\n".join(lines) + "\r\n")
    tmp.close()
    return Path(tmp.name)


def register_windows_credential(host: str, username: str, password: str) -> bool:
    """Stores RDP credentials in Windows Credential Manager (Windows only)."""
    if not _IS_WINDOWS or not host or not username or not password:
        return False
    target = f"TERMSRV/{host}"
    try:
        proc = subprocess.run(
            ["cmdkey.exe", f"/generic:{target}", f"/user:{username}", f"/pass:{password}"],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=_CREATE_NO_WINDOW,
        )
        return proc.returncode == 0
    except Exception:
        return False


def delete_windows_credential(host: str) -> None:
    if not _IS_WINDOWS or not host:
        return
    try:
        subprocess.run(
            ["cmdkey.exe", f"/delete:TERMSRV/{host}"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_CREATE_NO_WINDOW,
        )
    except Exception:
        pass


def launch_native_rdp(
    conn: ServerConnection,
    embedded: bool = True,
    width: int = 1280,
    height: int = 760,
) -> ActiveMstscSession:
    """Launches the native/external RDP client on Windows, Linux, or macOS."""
    if _IS_WINDOWS:
        host = conn.host.strip()
        user = conn.full_username.strip()
        has_creds = bool(user and conn.password)
        cleanup_cmdkey = False
        if has_creds:
            register_windows_credential(host, user, conn.password)
            cleanup_cmdkey = not conn.remember_credentials
        elif not conn.remember_credentials:
            delete_windows_credential(host)

        rdp_path = write_rdp_file(conn, embedded=embedded, width=width, height=height)
        proc = subprocess.Popen(["mstsc.exe", str(rdp_path)])
        return ActiveMstscSession(
            server_id=conn.id,
            conn=conn,
            process=proc,
            rdp_file=rdp_path,
            started_at=datetime.now(),
            cleanup_cmdkey=cleanup_cmdkey,
        )

    kind, path = detect_unix_rdp_client(prefer_embeddable=False)
    if kind in ("xfreerdp", "sdl-freerdp", "wlfreerdp"):
        cmd = build_freerdp_command(path, conn, width=width, height=height, fullscreen=False)
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return ActiveMstscSession(
            server_id=conn.id,
            conn=conn,
            process=proc,
            rdp_file=None,
            started_at=datetime.now(),
        )

    if kind == "macos-app":
        rdp_path = write_rdp_file(conn, embedded=False, width=width, height=height)
        proc = subprocess.Popen(["open", "-a", path, str(rdp_path)])
        return ActiveMstscSession(
            server_id=conn.id,
            conn=conn,
            process=proc,
            rdp_file=rdp_path,
            started_at=datetime.now(),
        )

    if kind == "remmina":
        rdp_path = write_rdp_file(conn, embedded=False, width=width, height=height)
        proc = subprocess.Popen([path, "-c", str(rdp_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return ActiveMstscSession(
            server_id=conn.id,
            conn=conn,
            process=proc,
            rdp_file=rdp_path,
            started_at=datetime.now(),
        )

    if kind == "rdesktop":
        host = conn.host.strip()
        port = int(conn.port or 3389)
        domain, username = split_rdp_user(conn)
        cmd = [path, f"{host}:{port}", "-g", f"{max(800, int(width))}x{max(600, int(height))}"]
        if username:
            cmd.extend(["-u", username])
        if domain:
            cmd.extend(["-d", domain])
        if conn.password:
            cmd.extend(["-p", conn.password])
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return ActiveMstscSession(
            server_id=conn.id,
            conn=conn,
            process=proc,
            rdp_file=None,
            started_at=datetime.now(),
        )

    # Last fallback on macOS/Linux: open .rdp with OS default handler
    rdp_path = write_rdp_file(conn, embedded=False, width=width, height=height)
    opener = "open" if _IS_MACOS else "xdg-open"
    proc = subprocess.Popen([opener, str(rdp_path)])
    return ActiveMstscSession(
        server_id=conn.id,
        conn=conn,
        process=proc,
        rdp_file=rdp_path,
        started_at=datetime.now(),
    )
