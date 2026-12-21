"""Non-blocking file transfer worker for RDP Drag & Drop (SMB direct + Clipboard fallback)."""

from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Optional

from PySide6.QtCore import QThread, Signal

from app.core.models import ServerConnection
from app.services.file_search_service import is_local_host

_IS_WINDOWS = sys.platform == "win32"
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if _IS_WINDOWS else 0
_CHUNK_SIZE = 256 * 1024  # 256 KB chunks for responsive progress & <50ms cancel


def resolve_unique_destination(dest_dir: Path, name: str) -> Path:
    """Returns a non-colliding path inside dest_dir (e.g. doc.pdf -> doc (1).pdf)."""
    candidate = dest_dir / name
    if not candidate.exists():
        return candidate
    p = Path(name)
    stem = p.stem if p.suffix else p.name
    suffix = p.suffix if p.suffix else ""
    idx = 1
    while True:
        alt = dest_dir / f"{stem} ({idx}){suffix}"
        if not alt.exists():
            return alt
        idx += 1


def count_transfer_bytes(paths: list[str]) -> tuple[int, int]:
    """Counts (total_files, total_bytes) recursively across dropped files and folders."""
    total_files = 0
    total_bytes = 0
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_file():
            try:
                total_bytes += p.stat().st_size
                total_files += 1
            except OSError:
                pass
        elif p.is_dir():
            for root, _dirs, files in os.walk(p):
                for fn in files:
                    fp = Path(root) / fn
                    try:
                        total_bytes += fp.stat().st_size
                        total_files += 1
                    except OSError:
                        pass
    return total_files, total_bytes


def format_speed(bytes_per_sec: float) -> str:
    if bytes_per_sec <= 0:
        return "0 KB/s"
    if bytes_per_sec >= 1024 * 1024:
        return f"{bytes_per_sec / (1024 * 1024):.1f} MB/s"
    return f"{bytes_per_sec / 1024:.0f} KB/s"


def probe_smb_port(host: str, timeout_s: float = 0.35) -> bool:
    """Fast TCP pre-probe on SMB port 445 before attempting share access."""
    h = (host or "").strip()
    if not h:
        return False
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_s)
    try:
        sock.connect((h, 445))
        return True
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _clean_username(username: str) -> str:
    u = (username or "").strip()
    if "\\" in u:
        u = u.rsplit("\\", 1)[-1]
    if "@" in u:
        u = u.split("@", 1)[0]
    return u.strip()


def authenticate_smb_share(host: str, username: str, domain: str, password: str) -> bool:
    """Authenticates \\\\host\\C$ using saved RDP credentials (never logs secrets)."""
    if not _IS_WINDOWS:
        return False
    h = (host or "").strip()
    if not h or is_local_host(h):
        return True
    u = (username or "").strip()
    if not u or not password:
        return False
    full_user = f"{domain.strip()}\\{u}" if (domain and domain.strip() and "\\" not in u and "@" not in u) else u
    share = f"\\\\{h}\\C$"
    try:
        res = subprocess.run(
            ["net", "use", share, password, f"/user:{full_user}", "/persistent:no"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=6.0,
            creationflags=_CREATE_NO_WINDOW,
        )
        return res.returncode == 0
    except Exception:
        return False


def resolve_remote_desktop_dir(
    host: str,
    username: str,
    override_dest_dir: Optional[Path] = None,
) -> Optional[Path]:
    """Resolves the writable destination folder on the target server."""
    if override_dest_dir is not None:
        d = Path(override_dest_dir)
        d.mkdir(parents=True, exist_ok=True)
        return d

    h = (host or "").strip()
    if not h:
        return None
    base = Path(f"\\\\{h}\\C$") if not is_local_host(h) else Path("C:\\")
    clean_u = _clean_username(username)

    candidates: list[Path] = []
    if clean_u:
        candidates.append(base / "Users" / clean_u / "Desktop")
        candidates.append(base / "Users" / clean_u / "Escritorio")
    candidates.append(base / "Users" / "Administrator" / "Desktop")

    for cand in candidates:
        try:
            if cand.is_dir():
                return cand
        except OSError:
            continue

    fallback = base / "Crashing-RDP-Transfers"
    try:
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback
    except OSError:
        return None


class RdpFileTransferWorker(QThread):
    """Streams dropped files/folders to a remote server via SMB with clipboard fallback."""

    progress_updated = Signal(int, str, str)    # percent, current_name, speed_str
    transfer_finished = Signal(bool, str, str)  # ok, mode, summary_msg

    def __init__(
        self,
        conn: ServerConnection,
        paths: list[str],
        override_dest_dir: Optional[Path] = None,
        smb_port_override: Optional[bool] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.conn = conn
        self.paths = [str(p) for p in (paths or []) if p]
        self.override_dest_dir = Path(override_dest_dir) if override_dest_dir is not None else None
        self._smb_port_override = smb_port_override
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def _copy_file_chunked(
        self,
        src_file: Path,
        dst_file: Path,
        bytes_done: int,
        total_bytes: int,
        t_start: float,
        last_emit: list[float],
    ) -> tuple[int, bool]:
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        copied_for_file = 0
        with src_file.open("rb") as rf, dst_file.open("wb") as wf:
            while True:
                if self._stop_flag:
                    return bytes_done, False
                buf = rf.read(_CHUNK_SIZE)
                if not buf:
                    break
                wf.write(buf)
                n = len(buf)
                bytes_done += n
                copied_for_file += n
                now_m = time.monotonic()
                if now_m - last_emit[0] >= 0.04 or bytes_done == total_bytes:
                    last_emit[0] = now_m
                    pct = int((bytes_done * 100) / max(1, total_bytes)) if total_bytes > 0 else 100
                    elapsed = max(0.001, now_m - t_start)
                    self.progress_updated.emit(min(99, pct), src_file.name, format_speed(bytes_done / elapsed))
        if copied_for_file == 0 and total_bytes == 0:
            self.progress_updated.emit(99, src_file.name, "0 KB/s")
        return bytes_done, True

    def run(self) -> None:
        valid_paths = [Path(p) for p in self.paths if os.path.exists(p)]
        if not valid_paths:
            self.transfer_finished.emit(False, "error", "No se encontraron archivos locales válidos para transferir.")
            return

        can_try_smb = (
            self.override_dest_dir is not None
            or (self._smb_port_override is True)
            or (
                self._smb_port_override is None
                and (is_local_host(self.conn.host) or probe_smb_port(self.conn.host))
            )
        )

        if can_try_smb:
            try:
                if self.override_dest_dir is None and not is_local_host(self.conn.host):
                    if self.conn.username and self.conn.password:
                        authenticate_smb_share(
                            self.conn.host,
                            self.conn.username,
                            self.conn.domain,
                            self.conn.password,
                        )
                dest_dir = resolve_remote_desktop_dir(
                    self.conn.host,
                    self.conn.username,
                    override_dest_dir=self.override_dest_dir,
                )
                if dest_dir is not None:
                    total_files, total_bytes = count_transfer_bytes([str(p) for p in valid_paths])
                    bytes_done = 0
                    t_start = time.monotonic()
                    last_emit = [0.0]
                    created_targets: list[Path] = []
                    for src_item in valid_paths:
                        if self._stop_flag:
                            break
                        dst_item = resolve_unique_destination(dest_dir, src_item.name)
                        if src_item.is_file():
                            created_targets.append(dst_item)
                            bytes_done, ok = self._copy_file_chunked(
                                src_item, dst_item, bytes_done, total_bytes, t_start, last_emit
                            )
                            if not ok:
                                try:
                                    dst_item.unlink(missing_ok=True)
                                except OSError:
                                    pass
                                self.transfer_finished.emit(False, "cancelled", "Transferencia cancelada por el usuario.")
                                return
                        elif src_item.is_dir():
                            dst_item.mkdir(parents=True, exist_ok=True)
                            created_targets.append(dst_item)
                            for root, _dirs, files in os.walk(src_item):
                                if self._stop_flag:
                                    self.transfer_finished.emit(
                                        False, "cancelled", "Transferencia cancelada por el usuario."
                                    )
                                    return
                                rel_dir = Path(root).relative_to(src_item)
                                target_sub = dst_item / rel_dir
                                target_sub.mkdir(parents=True, exist_ok=True)
                                for fn in files:
                                    if self._stop_flag:
                                        self.transfer_finished.emit(
                                            False, "cancelled", "Transferencia cancelada por el usuario."
                                        )
                                        return
                                    sf = Path(root) / fn
                                    df = target_sub / fn
                                    bytes_done, ok = self._copy_file_chunked(
                                        sf, df, bytes_done, total_bytes, t_start, last_emit
                                    )
                                    if not ok:
                                        try:
                                            df.unlink(missing_ok=True)
                                        except OSError:
                                            pass
                                        self.transfer_finished.emit(
                                            False, "cancelled", "Transferencia cancelada por el usuario."
                                        )
                                        return

                    if self._stop_flag:
                        self.transfer_finished.emit(False, "cancelled", "Transferencia cancelada por el usuario.")
                        return

                    self.progress_updated.emit(100, "", "")
                    label = dest_dir.name if dest_dir.name else str(dest_dir)
                    count_lbl = len(valid_paths) if len(valid_paths) > 0 else total_files
                    self.transfer_finished.emit(
                        True,
                        "smb",
                        f"✓ {count_lbl} elemento(s) transferido(s) a {label}",
                    )
                    return
            except Exception as exc:
                if self._stop_flag:
                    self.transfer_finished.emit(False, "cancelled", "Transferencia cancelada por el usuario.")
                    return
                smb_err = str(exc)
            else:
                smb_err = "Sin acceso de escritura a la carpeta compartida del servidor."
        else:
            smb_err = f"Puerto SMB 445 no accesible en {self.conn.host}."

        if _IS_WINDOWS and self.conn.redirect_clipboard and not self._stop_flag:
            self.transfer_finished.emit(
                True,
                "clipboard_fallback",
                "Enviando archivo(s) vía portapapeles RDP (Ctrl+V)...",
            )
            return

        self.transfer_finished.emit(
            False,
            "error",
            f"No se pudo transferir: {smb_err}",
        )
