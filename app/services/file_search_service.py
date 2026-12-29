"""Fast non-blocking file search across local and external/network drives of local PC and remote servers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import fnmatch
import functools
import json
import os
import socket
import subprocess
import sys
from typing import Optional

from PySide6.QtCore import QThread, Signal

from app.core.models import ServerConnection

_IS_WINDOWS = sys.platform == "win32"

_SKIP_DIR_NAMES = {
    "$recycle.bin",
    "system volume information",
    "winsxs",
    "servicing",
    "assembly",
    "installer",
    "node_modules",
    ".git",
    "__pycache__",
}


@dataclass
class FileSearchResult:
    name: str
    local_path: str       # Canonical local-style path on that server, e.g. C:\Carpeta\doc.pdf
    size_bytes: int
    modified_str: str
    is_dir: bool
    drive_kind: str       # "Local", "Externo", "Red"
    host: str


@functools.lru_cache(maxsize=1)
def _local_host_names() -> frozenset[str]:
    names = {"", "localhost", "127.0.0.1", "::1", "."}
    try:
        names.add(socket.gethostname().lower())
    except Exception:
        pass
    try:
        names.add(socket.getfqdn().lower())
    except Exception:
        pass
    return frozenset(names)


def is_local_host(host: str) -> bool:
    return (host or "").strip().lower() in _local_host_names()


def format_search_path(local_path: str, host: str, remote_mode: bool) -> str:
    """Formats a file path either in local format (C:\\...) or remote admin share format (\\\\host\\C$\\...)."""
    p = (local_path or "").strip()
    if not p:
        return ""
    if not remote_mode:
        return p
    if p.startswith("\\\\"):
        return p
    if len(p) >= 2 and p[1] == ":":
        drv = p[0].upper()
        rest = p[2:]
        if rest and not rest.startswith("\\"):
            rest = "\\" + rest
        target_host = (host or "").strip()
        if is_local_host(target_host):
            try:
                target_host = socket.gethostname()
            except Exception:
                target_host = "localhost"
        return f"\\\\{target_host}\\{drv}${rest}"
    return p


def format_file_size(num_bytes: int) -> str:
    val = max(0, int(num_bytes))
    if val < 1024:
        return f"{val} B"
    if val < 1024 * 1024:
        return f"{val / 1024:.1f} KB"
    if val < 1024 * 1024 * 1024:
        return f"{val / (1024 * 1024):.2f} MB"
    return f"{val / (1024 ** 3):.2f} GB"


def _matches_query(name: str, query_lower: str, has_wildcards: bool) -> bool:
    low = name.lower()
    if has_wildcards:
        return fnmatch.fnmatch(low, query_lower)
    return query_lower in low


def _discover_local_drives(scope: str) -> list[tuple[str, str]]:
    """Returns list of (root_path, kind_label) for local PC drives according to scope."""
    drives: list[tuple[str, str]] = []
    if _IS_WINDOWS:
        import ctypes

        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if not (mask & (1 << i)):
                continue
            letter = chr(ord("A") + i)
            root = f"{letter}:\\"
            dtype = ctypes.windll.kernel32.GetDriveTypeW(root)
            # 2=Removable/USB, 3=Fixed Local, 4=Network/Mapped
            if dtype == 3:
                kind = "Local"
            elif dtype == 2:
                kind = "Externo"
            elif dtype == 4:
                kind = "Red"
            else:
                continue

            if scope == "local" and kind != "Local":
                continue
            if scope == "external" and kind == "Local":
                continue
            if len(scope) == 2 and scope[1] == ":" and letter.upper() != scope[0].upper():
                continue
            drives.append((root, kind))
    else:
        drives.append(("/", "Local"))
    return drives


def _discover_remote_drives_wmi(conn: ServerConnection, scope: str) -> list[tuple[str, str]]:
    """Discovers local (DriveType=3), external/USB (2), and network (4) drives on a remote Windows server."""
    if not _IS_WINDOWS:
        return []
    import pythoncom
    import win32com.client
    from app.services.monitor_service import (
        _WBEM_AUTH_PKT_PRIVACY,
        _WBEM_FLAG_CONNECT_USE_MAX_WAIT,
        _WBEM_IMPERSONATION_IMPERSONATE,
        _wmi_credential_variants,
    )

    def _query() -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        svc = None
        for user, pwd, authority in _wmi_credential_variants(conn):
            try:
                svc = locator.ConnectServer(
                    conn.host,
                    "root\\cimv2",
                    user,
                    pwd,
                    "",
                    authority,
                    _WBEM_FLAG_CONNECT_USE_MAX_WAIT,
                )
                svc.Security_.ImpersonationLevel = _WBEM_IMPERSONATION_IMPERSONATE
                svc.Security_.AuthenticationLevel = _WBEM_AUTH_PKT_PRIVACY
                break
            except Exception:
                svc = None
        if svc is None:
            return []

        for d in svc.ExecQuery("SELECT DeviceID, DriveType FROM Win32_LogicalDisk WHERE DriveType = 2 OR DriveType = 3 OR DriveType = 4"):
            dev = str(d.DeviceID or "").strip().upper()
            if len(dev) < 2 or dev[1] != ":":
                continue
            dt = int(d.DriveType or 0)
            kind = "Local" if dt == 3 else ("Externo" if dt == 2 else "Red")
            if scope == "local" and kind != "Local":
                continue
            if scope == "external" and kind == "Local":
                continue
            if len(scope) == 2 and scope[1] == ":" and dev[0] != scope[0].upper():
                continue
            found.append((dev[0], kind))
        return found

    drives: list[tuple[str, str]] = []
    pythoncom.CoInitialize()
    try:
        drives = _query()
    except Exception:
        return []
    finally:
        pythoncom.CoUninitialize()
    return drives


def _ensure_smb_auth(conn: ServerConnection) -> None:
    """Establishes an authenticated SMB IPC$ session if credentials are configured."""
    if not _IS_WINDOWS or not conn.full_username or not conn.password:
        return
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        subprocess.run(
            ["net", "use", f"\\\\{conn.host}\\IPC$", conn.password, f"/user:{conn.full_username}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            creationflags=creation_flags,
        )
    except Exception:
        pass


_WINRM_SEARCH_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$target = $env:CRDP_HOST
$user = $env:CRDP_USER
$pass = $env:CRDP_PASS
$query = $env:CRDP_QUERY
$scope = $env:CRDP_SCOPE
$maxRes = [int]$env:CRDP_MAX

$cred = $null
if ($user -and $pass) {
    $sec = ConvertTo-SecureString $pass -AsPlainText -Force
    $cred = New-Object System.Management.Automation.PSCredential($user, $sec)
}

$sb = {
    param($q, $sc, $limit)
    $ErrorActionPreference = 'SilentlyContinue'
    $disks = @(Get-CimInstance Win32_LogicalDisk | Where-Object { $_.DriveType -in 2,3,4 })
    $pattern = if ($q -match '[\*\?]') { $q } else { "*$q*" }
    $count = 0
    foreach ($d in $disks) {
        $letter = $d.DeviceID.TrimEnd(':')
        $kind = if ($d.DriveType -eq 3) { 'Local' } elseif ($d.DriveType -eq 2) { 'Externo' } else { 'Red' }
        if ($sc -eq 'local' -and $kind -ne 'Local') { continue }
        if ($sc -eq 'external' -and $kind -eq 'Local') { continue }
        if ($sc.Length -eq 2 -and $sc[1] -eq ':' -and $letter.ToUpper() -ne $sc[0].ToString().ToUpper()) { continue }
        $root = "$($d.DeviceID)\"
        Get-ChildItem -LiteralPath $root -Filter $pattern -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object {
            if ($count -ge $limit) { return }
            $count++
            [PSCustomObject]@{
                name = $_.Name
                path = $_.FullName
                size = if ($_.PSIsContainer) { 0 } else { [int64]$_.Length }
                mod  = $_.LastWriteTime.ToString('dd/MM/yyyy HH:mm')
                dir  = [bool]$_.PSIsContainer
                kind = $kind
            } | ConvertTo-Json -Compress
        }
        if ($count -ge $limit) { break }
    }
}

$p = @{ ComputerName = $target; ScriptBlock = $sb; ArgumentList = @($query, $scope, $maxRes) }
if ($cred) { $p['Credential'] = $cred }
Invoke-Command @p
"""


class FileSearchWorker(QThread):
    """Non-blocking file search across local & external drives of a local or remote server."""

    result_found = Signal(object)   # FileSearchResult
    status_changed = Signal(str)
    search_error = Signal(str)
    search_finished = Signal(int)

    def __init__(
        self,
        conn: ServerConnection,
        query: str,
        scope: str = "all",
        max_results: int = 500,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.conn = conn
        self.query = (query or "").strip()
        self.scope = scope or "all"
        self.max_results = max(50, min(2000, max_results))
        self._stop_flag = False
        self._active_proc: Optional[subprocess.Popen] = None

    def stop(self) -> None:
        self._stop_flag = True
        proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def run(self) -> None:
        if not self.query:
            self.search_error.emit("Ingresá un nombre o patrón de archivo para buscar (ej: factura, *.pdf).")
            self.search_finished.emit(0)
            return

        q_low = self.query.lower()
        has_wild = any(ch in q_low for ch in ("*", "?", "["))
        found_count = 0

        try:
            if is_local_host(self.conn.host):
                drives = _discover_local_drives(self.scope)
                if not drives:
                    self.search_error.emit("No se encontraron unidades disponibles para el filtro elegido.")
                    self.search_finished.emit(0)
                    return
                for root, kind in drives:
                    if self._stop_flag or found_count >= self.max_results:
                        break
                    self.status_changed.emit(f"Buscando en {root} ({kind})...")
                    found_count = self._walk_dir(
                        scan_root=root,
                        local_prefix=root.rstrip("\\"),
                        drive_kind=kind,
                        q_low=q_low,
                        has_wild=has_wild,
                        found_count=found_count,
                    )
                self.search_finished.emit(found_count)
                return

            # Remote Windows server: try fast server-side WinRM first, then SMB admin shares (C$, D$, ...)
            self.status_changed.emit(f"Conectando con {self.conn.host} para buscar '{self.query}'...")
            winrm_ok, winrm_count = self._try_remote_winrm()
            if self._stop_flag:
                self.search_finished.emit(winrm_count)
                return
            if winrm_ok:
                self.search_finished.emit(winrm_count)
                return

            # Fallback: SMB administrative shares (\\host\C$, \\host\D$, ...)
            self.status_changed.emit(f"Consultando unidades de {self.conn.host} vía SMB (C$, D$, ...)...")
            _ensure_smb_auth(self.conn)
            if self._stop_flag:
                self.search_finished.emit(0)
                return

            remote_drives = _discover_remote_drives_wmi(self.conn, self.scope)
            if not remote_drives:
                # Probe common drive letters directly over SMB if WMI is firewalled
                letters = (
                    [self.scope[0].upper()]
                    if (len(self.scope) == 2 and self.scope[1] == ":")
                    else ["C", "D", "E", "F", "G", "H"]
                )
                for lt in letters:
                    if self._stop_flag:
                        break
                    unc = f"\\\\{self.conn.host}\\{lt}$"
                    if os.path.isdir(unc):
                        remote_drives.append((lt, "Local" if lt == "C" else "Local / Externo"))

            if not remote_drives:
                self.search_error.emit(
                    f"No se pudo acceder a los discos de {self.conn.host}.\n"
                    "Verificá credenciales de Administrador y que WinRM (5985) o SMB (445 / recursos C$, D$) "
                    "estén habilitados."
                )
                self.search_finished.emit(0)
                return

            for letter, kind in remote_drives:
                if self._stop_flag or found_count >= self.max_results:
                    break
                unc_root = f"\\\\{self.conn.host}\\{letter}$"
                if not os.path.isdir(unc_root):
                    continue
                self.status_changed.emit(f"Buscando en {letter}:\\ ({kind}) de {self.conn.host}...")
                found_count = self._walk_dir(
                    scan_root=unc_root,
                    local_prefix=f"{letter}:",
                    drive_kind=kind,
                    q_low=q_low,
                    has_wild=has_wild,
                    found_count=found_count,
                )

            self.search_finished.emit(found_count)
        except Exception as exc:
            if not self._stop_flag:
                self.search_error.emit(f"Error durante la búsqueda: {exc}")
            self.search_finished.emit(found_count)

    def _try_remote_winrm(self) -> tuple[bool, int]:
        if not _IS_WINDOWS:
            return False, 0
        env = os.environ.copy()
        env["CRDP_HOST"] = self.conn.host
        env["CRDP_USER"] = self.conn.full_username
        env["CRDP_PASS"] = self.conn.password
        env["CRDP_QUERY"] = self.query
        env["CRDP_SCOPE"] = self.scope
        env["CRDP_MAX"] = str(self.max_results)

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        count = 0
        try:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINRM_SEARCH_PS],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=creation_flags,
            )
            self._active_proc = proc
            if proc.stdout:
                for line in proc.stdout:
                    if self._stop_flag:
                        break
                    txt = line.strip()
                    if not txt.startswith("{"):
                        continue
                    try:
                        item = json.loads(txt)
                    except json.JSONDecodeError:
                        continue
                    res = FileSearchResult(
                        name=str(item.get("name") or ""),
                        local_path=str(item.get("path") or ""),
                        size_bytes=int(item.get("size") or 0),
                        modified_str=str(item.get("mod") or ""),
                        is_dir=bool(item.get("dir", False)),
                        drive_kind=str(item.get("kind") or "Local"),
                        host=self.conn.host,
                    )
                    if res.local_path:
                        count += 1
                        self.result_found.emit(res)
                        if count >= self.max_results:
                            break
            rc = proc.wait(timeout=4) if not self._stop_flag else 1
            self._active_proc = None
            return (rc == 0 or count > 0), count
        except Exception:
            self._active_proc = None
            return False, count

    def _walk_dir(
        self,
        scan_root: str,
        local_prefix: str,
        drive_kind: str,
        q_low: str,
        has_wild: bool,
        found_count: int,
    ) -> int:
        root_clean = scan_root.rstrip("\\")
        stack = [scan_root]
        while stack and not self._stop_flag and found_count < self.max_results:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        if self._stop_flag or found_count >= self.max_results:
                            break
                        name = entry.name
                        try:
                            is_dir = entry.is_dir(follow_symlinks=False)
                        except OSError:
                            continue

                        if _matches_query(name, q_low, has_wild):
                            rel = entry.path[len(root_clean):]
                            if not rel.startswith("\\"):
                                rel = "\\" + rel
                            local_full = f"{local_prefix}{rel}"
                            size_b = 0
                            mod_str = ""
                            try:
                                st = entry.stat(follow_symlinks=False)
                                size_b = 0 if is_dir else int(st.st_size)
                                mod_str = datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")
                            except OSError:
                                pass

                            found_count += 1
                            self.result_found.emit(
                                FileSearchResult(
                                    name=name,
                                    local_path=local_full,
                                    size_bytes=size_b,
                                    modified_str=mod_str,
                                    is_dir=is_dir,
                                    drive_kind=drive_kind,
                                    host=self.conn.host,
                                )
                            )

                        if is_dir and name.lower() not in _SKIP_DIR_NAMES:
                            stack.append(entry.path)
            except OSError:
                continue
        return found_count
