"""Remote Windows user session discovery and Task-Manager-style WTSSendMessageW sender.

Cascade (Windows Server 2012-2025, Domain & Workgroup):
1. Native `wtsapi32.dll` (`WTSEnumerateSessionsW` / `WTSSendMessageW`) — exact custom title + message.
2. WinRM / PowerShell remote `WTSSendMessageW` (credentials passed via env vars, never CLI args).
3. `msg.exe` fallback (standard Windows title) if both WTS RPC and WinRM fail.
"""

from __future__ import annotations

import base64
import ctypes
from dataclasses import dataclass
import json
import os
import re
import socket
import subprocess
import sys
from typing import Optional

from PySide6.QtCore import QThread, Signal

from app.core.models import ServerConnection
from app.services.monitor_service import (
    _WBEM_AUTH_PKT_PRIVACY,
    _WBEM_FLAG_CONNECT_USE_MAX_WAIT,
    _WBEM_IMPERSONATION_IMPERSONATE,
    _wmi_credential_variants,
)

_IS_WINDOWS = sys.platform == "win32"

_WTS_CURRENT_SERVER_HANDLE = 0
_WTS_USER_NAME = 5
_WTS_DOMAIN_NAME = 7

_WTS_STATE_LABELS = {
    0: "Activa",
    1: "Conectada",
    2: "Consultando",
    3: "En sombra",
    4: "Desconectada",
    5: "Inactiva",
    6: "Escuchando",
    7: "Reiniciando",
    8: "Apagada",
    9: "Iniciando",
}

# MB_OK | MB_ICONINFORMATION | MB_TOPMOST
_MB_STYLE_INFO_TOPMOST = 0x00000000 | 0x00000040 | 0x00040000

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if _IS_WINDOWS else 0

if _IS_WINDOWS:
    from ctypes import wintypes

    class _WTS_SESSION_INFOW(ctypes.Structure):
        _fields_ = [
            ("SessionId", wintypes.DWORD),
            ("pWinStationName", wintypes.LPWSTR),
            ("State", ctypes.c_int),
        ]


@dataclass(frozen=True)
class RdpUserSession:
    """Represents a logged-in Windows user session on a target host."""

    session_id: int
    username: str
    domain: str = ""
    state: str = "Activa"
    station: str = ""

    @property
    def full_user(self) -> str:
        if self.domain and self.username:
            return f"{self.domain}\\{self.username}"
        return self.username

    @property
    def display_label(self) -> str:
        user_txt = self.full_user or f"Sesión {self.session_id}"
        return f"{user_txt} (Sesión {self.session_id} · {self.state})"


def _is_local_host(host: str) -> bool:
    h = (host or "").strip().lower()
    if h in {"", "localhost", "127.0.0.1", "::1", "."}:
        return True
    try:
        if h == socket.gethostname().lower() or h == socket.getfqdn().lower():
            return True
    except Exception:
        pass
    return False


def _wts_query_str(wtsapi, handle, session_id: int, info_class: int) -> str:
    buf = ctypes.c_void_p()
    bytes_ret = wintypes.DWORD(0)
    ok = wtsapi.WTSQuerySessionInformationW(
        handle,
        wintypes.DWORD(session_id),
        info_class,
        ctypes.byref(buf),
        ctypes.byref(bytes_ret),
    )
    if not ok or not buf.value:
        return ""
    try:
        val = ctypes.wstring_at(buf.value)
        return (val or "").strip()
    finally:
        wtsapi.WTSFreeMemory(buf)


def _setup_wtsapi():
    wtsapi = ctypes.WinDLL("wtsapi32", use_last_error=True)
    wtsapi.WTSOpenServerW.argtypes = [wintypes.LPCWSTR]
    wtsapi.WTSOpenServerW.restype = wintypes.HANDLE
    wtsapi.WTSCloseServer.argtypes = [wintypes.HANDLE]
    wtsapi.WTSCloseServer.restype = None
    wtsapi.WTSEnumerateSessionsW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_WTS_SESSION_INFOW)),
        ctypes.POINTER(wintypes.DWORD),
    ]
    wtsapi.WTSEnumerateSessionsW.restype = wintypes.BOOL
    wtsapi.WTSQuerySessionInformationW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.DWORD),
    ]
    wtsapi.WTSQuerySessionInformationW.restype = wintypes.BOOL
    wtsapi.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    wtsapi.WTSFreeMemory.restype = None
    wtsapi.WTSSendMessageW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.BOOL,
    ]
    wtsapi.WTSSendMessageW.restype = wintypes.BOOL
    return wtsapi


def _list_sessions_wts(host: str) -> list[RdpUserSession]:
    wtsapi = _setup_wtsapi()
    is_local = _is_local_host(host)
    handle = _WTS_CURRENT_SERVER_HANDLE if is_local else wtsapi.WTSOpenServerW(host)
    if not is_local and not handle:
        err = ctypes.get_last_error()
        raise OSError(err, f"WTSOpenServerW falló (código {err})")

    try:
        p_info = ctypes.POINTER(_WTS_SESSION_INFOW)()
        count = wintypes.DWORD(0)
        ok = wtsapi.WTSEnumerateSessionsW(handle, 0, 1, ctypes.byref(p_info), ctypes.byref(count))
        if not ok:
            err = ctypes.get_last_error()
            raise OSError(err, f"WTSEnumerateSessionsW falló (código {err})")
        try:
            sessions: list[RdpUserSession] = []
            for idx in range(count.value):
                entry = p_info[idx]
                sid = int(entry.SessionId)
                username = _wts_query_str(wtsapi, handle, sid, _WTS_USER_NAME)
                if not username:
                    continue
                domain = _wts_query_str(wtsapi, handle, sid, _WTS_DOMAIN_NAME)
                station = (entry.pWinStationName or "").strip()
                state_lbl = _WTS_STATE_LABELS.get(int(entry.State), f"Estado {int(entry.State)}")
                sessions.append(
                    RdpUserSession(
                        session_id=sid,
                        username=username,
                        domain=domain,
                        state=state_lbl,
                        station=station,
                    )
                )
            sessions.sort(key=lambda s: (0 if s.state == "Activa" else 1, s.username.lower(), s.session_id))
            return sessions
        finally:
            if p_info:
                wtsapi.WTSFreeMemory(p_info)
    finally:
        if not is_local and handle:
            wtsapi.WTSCloseServer(handle)


def _send_message_wts(
    host: str,
    session_ids: list[int],
    title: str,
    message: str,
    timeout_sec: int = 0,
) -> tuple[int, str]:
    wtsapi = _setup_wtsapi()
    is_local = _is_local_host(host)
    handle = _WTS_CURRENT_SERVER_HANDLE if is_local else wtsapi.WTSOpenServerW(host)
    if not is_local and not handle:
        err = ctypes.get_last_error()
        raise OSError(err, f"WTSOpenServerW falló (código {err})")

    sent = 0
    last_err = ""
    title_bytes = len(title.encode("utf-16-le"))
    msg_bytes = len(message.encode("utf-16-le"))
    try:
        for sid in session_ids:
            resp = wintypes.DWORD(0)
            ok = wtsapi.WTSSendMessageW(
                handle,
                wintypes.DWORD(int(sid)),
                title,
                wintypes.DWORD(title_bytes),
                message,
                wintypes.DWORD(msg_bytes),
                wintypes.DWORD(_MB_STYLE_INFO_TOPMOST),
                wintypes.DWORD(max(0, int(timeout_sec))),
                ctypes.byref(resp),
                False,  # bWait = False (non-blocking pop-up)
            )
            if ok:
                sent += 1
            else:
                err = ctypes.get_last_error()
                last_err = f"Sesión {sid}: error Win32 {err}"
    finally:
        if not is_local and handle:
            wtsapi.WTSCloseServer(handle)
    return sent, last_err


_WINRM_LIST_SESSIONS_PS = r"""
$ErrorActionPreference = 'Stop'
$target = $env:CRDP_HOST
$user = $env:CRDP_USER
$pass = $env:CRDP_PASS
$cred = $null
if ($user -and $pass) {
    $sec = ConvertTo-SecureString $pass -AsPlainText -Force
    $cred = New-Object System.Management.Automation.PSCredential($user, $sec)
}
$opt = New-PSSessionOption -SkipCACheck -SkipCNCheck -SkipRevocationCheck -OpenTimeout 8000 -OperationTimeout 10000 -ErrorAction SilentlyContinue
$p = @{ ComputerName = $target; SessionOption = $opt }
if ($cred) { $p['Credential'] = $cred }
$rows = Invoke-Command @p -ScriptBlock {
    $out = @()
    $raw = quser.exe 2>$null
    if ($raw) {
        foreach ($ln in ($raw | Select-Object -Skip 1)) {
            $clean = ($ln -replace '^>', '').Trim()
            if (-not $clean) { continue }
            $parts = $clean -split '\s{2,}'
            if ($parts.Count -ge 3) {
                $u = $parts[0].Trim()
                $st = ''
                $idVal = -1
                $stateLbl = 'Activa'
                if ($parts[1] -match '^\d+$') {
                    $idVal = [int]$parts[1]
                    $stateLbl = if ($parts[2] -match 'Disc|Desc') { 'Desconectada' } else { 'Activa' }
                } elseif ($parts[2] -match '^\d+$') {
                    $st = $parts[1].Trim()
                    $idVal = [int]$parts[2]
                    $stateLbl = if ($parts.Count -ge 4 -and $parts[3] -match 'Disc|Desc') { 'Desconectada' } else { 'Activa' }
                }
                if ($idVal -ge 0 -and $u) {
                    $out += [PSCustomObject]@{ session_id = $idVal; username = $u; domain = ''; state = $stateLbl; station = $st }
                }
            }
        }
    }
    $out
}
@($rows) | ConvertTo-Json -Depth 3 -Compress
"""

_WINRM_SEND_MSG_PS = r"""
$ErrorActionPreference = 'Stop'
$target = $env:CRDP_HOST
$user = $env:CRDP_USER
$pass = $env:CRDP_PASS
$title = $env:CRDP_TITLE
$msg = $env:CRDP_MSG
$sidsRaw = $env:CRDP_SIDS
$sids = @()
if ($sidsRaw) {
    foreach ($tok in ($sidsRaw -split ',')) {
        $n = 0
        if ([int]::TryParse($tok.Trim(), [ref]$n)) { $sids += $n }
    }
}
$cred = $null
if ($user -and $pass) {
    $sec = ConvertTo-SecureString $pass -AsPlainText -Force
    $cred = New-Object System.Management.Automation.PSCredential($user, $sec)
}
$opt = New-PSSessionOption -SkipCACheck -SkipCNCheck -SkipRevocationCheck -OpenTimeout 8000 -OperationTimeout 12000 -ErrorAction SilentlyContinue
$p = @{ ComputerName = $target; SessionOption = $opt }
if ($cred) { $p['Credential'] = $cred }
$sent = Invoke-Command @p -ArgumentList @($title, $msg, ,$sids) -ScriptBlock {
    param($t, $m, $ids)
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class CrdpWts {
    [DllImport("wtsapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    public static extern bool WTSSendMessageW(
        IntPtr hServer, int SessionId,
        string pTitle, int TitleLength,
        string pMessage, int MessageLength,
        int Style, int Timeout, out int pResponse, bool bWait);
}
"@ -ErrorAction SilentlyContinue
    $okCount = 0
    $tb = [System.Text.Encoding]::Unicode.GetByteCount($t)
    $mb = [System.Text.Encoding]::Unicode.GetByteCount($m)
    foreach ($sid in $ids) {
        $resp = 0
        if ([CrdpWts]::WTSSendMessageW([IntPtr]::Zero, [int]$sid, $t, $tb, $m, $mb, 0x00040040, 0, [ref]$resp, $false)) {
            $okCount++
        }
    }
    $okCount
}
Write-Output ("SENT=" + $sent)
"""


def _list_sessions_winrm(conn: ServerConnection) -> list[RdpUserSession]:
    env = os.environ.copy()
    env["CRDP_HOST"] = conn.host
    env["CRDP_USER"] = conn.full_username
    env["CRDP_PASS"] = conn.password
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _WINRM_LIST_SESSIONS_PS],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=16,
        env=env,
        creationflags=_CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Error WinRM").strip().splitlines()[0][:160]
        raise RuntimeError(err)
    raw_txt = (proc.stdout or "").strip()
    if not raw_txt:
        return []
    data = json.loads(raw_txt)
    if isinstance(data, dict):
        data = [data]
    sessions: list[RdpUserSession] = []
    for item in data:
        try:
            sid = int(item.get("session_id", -1))
            uname = str(item.get("username") or "").strip()
            if sid < 0 or not uname:
                continue
            sessions.append(
                RdpUserSession(
                    session_id=sid,
                    username=uname,
                    domain=str(item.get("domain") or "").strip(),
                    state=str(item.get("state") or "Activa").strip(),
                    station=str(item.get("station") or "").strip(),
                )
            )
        except Exception:
            continue
    sessions.sort(key=lambda s: (0 if s.state == "Activa" else 1, s.username.lower(), s.session_id))
    return sessions


def _send_message_winrm(
    conn: ServerConnection,
    session_ids: list[int],
    title: str,
    message: str,
) -> int:
    env = os.environ.copy()
    env["CRDP_HOST"] = conn.host
    env["CRDP_USER"] = conn.full_username
    env["CRDP_PASS"] = conn.password
    env["CRDP_TITLE"] = title
    env["CRDP_MSG"] = message
    env["CRDP_SIDS"] = ",".join(str(int(s)) for s in session_ids)
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _WINRM_SEND_MSG_PS],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=18,
        env=env,
        creationflags=_CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Error WinRM").strip().splitlines()[0][:160]
        raise RuntimeError(err)
    m = re.search(r"SENT=(\d+)", proc.stdout or "")
    return int(m.group(1)) if m else 0


def _send_message_msg_exe(host: str, target: str, message: str) -> None:
    tgt = (target or "*").strip() or "*"
    cmd = ["msg.exe", tgt, f"/SERVER:{host}", message] if not _is_local_host(host) else ["msg.exe", tgt, message]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        creationflags=_CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"msg.exe código {proc.returncode}").strip().splitlines()[0][:160]
        raise RuntimeError(err)


def _ensure_ipc_auth(conn: ServerConnection) -> None:
    """Authenticates \\\\host\\IPC$ via Windows MPR so WTS RPC works from Workgroup/VPN PCs."""
    if not _IS_WINDOWS or _is_local_host(conn.host):
        return
    user = (conn.full_username or "").strip()
    pwd = conn.password or ""
    if not user or not pwd:
        return
    try:
        class _NETRESOURCEW(ctypes.Structure):
            _fields_ = [
                ("dwScope", wintypes.DWORD),
                ("dwType", wintypes.DWORD),
                ("dwDisplayType", wintypes.DWORD),
                ("dwUsage", wintypes.DWORD),
                ("lpLocalName", wintypes.LPWSTR),
                ("lpRemoteName", wintypes.LPWSTR),
                ("lpComment", wintypes.LPWSTR),
                ("lpProvider", wintypes.LPWSTR),
            ]

        mpr = ctypes.WinDLL("mpr", use_last_error=True)
        mpr.WNetAddConnection2W.argtypes = [
            ctypes.POINTER(_NETRESOURCEW),
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
        ]
        mpr.WNetAddConnection2W.restype = wintypes.DWORD

        nr = _NETRESOURCEW()
        nr.dwType = 0  # RESOURCETYPE_ANY
        nr.lpRemoteName = f"\\\\{conn.host}\\IPC$"

        candidates = [user]
        if "\\" not in user and "@" not in user:
            candidates.append(f"{conn.host}\\{user}")

        for cand_user in candidates:
            rc = int(mpr.WNetAddConnection2W(ctypes.byref(nr), pwd, cand_user, 0))
            if rc in (0, 1219):  # NO_ERROR or ERROR_SESSION_CREDENTIAL_CONFLICT
                break
    except Exception:
        pass


def _ps_single_quote(value: str) -> str:
    return "'" + str(value or "").replace("'", "''") + "'"


def _build_local_wts_ps_encoded(session_ids: list[int], title: str, message: str) -> str:
    """Encodes a credential-free PowerShell script calling WTSSendMessageW locally on the server."""
    ids_csv = ",".join(str(int(s)) for s in session_ids if int(s) >= 0)
    script = (
        "Add-Type -TypeDefinition @'\n"
        "using System;\n"
        "using System.Runtime.InteropServices;\n"
        "public static class CrdpWts {\n"
        "    [DllImport(\"wtsapi32.dll\", SetLastError = true, CharSet = CharSet.Unicode)]\n"
        "    public static extern bool WTSSendMessageW(\n"
        "        IntPtr hServer, int SessionId,\n"
        "        string pTitle, int TitleLength,\n"
        "        string pMessage, int MessageLength,\n"
        "        int Style, int Timeout, out int pResponse, bool bWait);\n"
        "}\n"
        "'@ -ErrorAction SilentlyContinue\n"
        f"$t = {_ps_single_quote(title)}\n"
        f"$m = {_ps_single_quote(message)}\n"
        "$tb = [System.Text.Encoding]::Unicode.GetByteCount($t)\n"
        "$mb = [System.Text.Encoding]::Unicode.GetByteCount($m)\n"
        f"foreach ($sid in @({ids_csv})) {{\n"
        "    $resp = 0\n"
        "    [void][CrdpWts]::WTSSendMessageW([IntPtr]::Zero, [int]$sid, $t, $tb, $m, $mb, 0x00040040, 0, [ref]$resp, $false)\n"
        "}\n"
    )
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def _connect_wmi_service(conn: ServerConnection):
    import win32com.client

    locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
    last_exc: Optional[Exception] = None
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
            return svc
        except Exception as exc:
            last_exc = exc
    raise last_exc or RuntimeError("WMI ConnectServer falló")


def _list_sessions_wmi(conn: ServerConnection) -> list[RdpUserSession]:
    import pythoncom

    def _query() -> list[RdpUserSession]:
        svc = _connect_wmi_service(conn)
        seen_sids: set[int] = set()
        sessions: list[RdpUserSession] = []
        q = (
            "SELECT ProcessId, SessionId, Name FROM Win32_Process "
            "WHERE Name = 'explorer.exe' OR Name = 'sihost.exe' OR Name = 'rdpclip.exe'"
        )
        for proc in svc.ExecQuery(q):
            sid = int(getattr(proc, "SessionId", 0) or 0)
            if sid <= 0 or sid in seen_sids:
                continue
            try:
                out_params = proc.ExecMethod_("GetOwner")
                if int(getattr(out_params, "ReturnValue", 1) or 0) != 0:
                    continue
                user = str(getattr(out_params, "User", "") or "").strip()
                domain = str(getattr(out_params, "Domain", "") or "").strip()
            except Exception:
                continue
            if not user:
                continue
            seen_sids.add(sid)
            sessions.append(
                RdpUserSession(
                    session_id=sid,
                    username=user,
                    domain=domain,
                    state="Activa",
                    station="RDP/WMI",
                )
            )
        sessions.sort(key=lambda s: (s.username.lower(), s.session_id))
        return sessions

    pythoncom.CoInitialize()
    try:
        return _query()
    finally:
        pythoncom.CoUninitialize()


def _send_message_wmi(conn: ServerConnection, session_ids: list[int], title: str, message: str) -> int:
    import pythoncom

    if not session_ids:
        return 0
    encoded = _build_local_wts_ps_encoded(session_ids, title, message)
    cmd_line = f"powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand {encoded}"

    def _exec() -> int:
        svc = _connect_wmi_service(conn)
        proc_cls = svc.Get("Win32_Process")
        in_params = proc_cls.Methods_("Create").InParameters.SpawnInstance_()
        in_params.CommandLine = cmd_line
        out_params = proc_cls.ExecMethod_("Create", in_params)
        rc = int(getattr(out_params, "ReturnValue", -1))
        if rc != 0:
            raise RuntimeError(f"Win32_Process.Create devolvió código {rc}")
        return len(session_ids)

    pythoncom.CoInitialize()
    try:
        return _exec()
    finally:
        pythoncom.CoUninitialize()


def list_remote_sessions(conn: ServerConnection) -> tuple[list[RdpUserSession], str]:
    """Returns (sessions, source_label).

    - Localhost: WTS RPC -> WMI (PktPrivacy).
    - Remote hosts: WMI (PktPrivacy) FIRST (fast on servers with AllowRemoteRPC=0),
      then WTS RPC (with IPC$ auth), then WinRM.
    """
    if not _IS_WINDOWS:
        return ([], "No disponible fuera de Windows")

    is_local = _is_local_host(conn.host)
    errors: list[str] = []

    if not is_local:
        try:
            sessions = _list_sessions_wmi(conn)
            return (sessions, "WMI / DCOM")
        except Exception as exc:
            errors.append(f"WMI: {exc}")

    _ensure_ipc_auth(conn)
    try:
        sessions = _list_sessions_wts(conn.host)
        return (sessions, "WTS / RPC")
    except Exception as exc:
        errors.append(f"WTS: {exc}")

    if is_local:
        try:
            sessions = _list_sessions_wmi(conn)
            return (sessions, "WMI / DCOM")
        except Exception as exc:
            errors.append(f"WMI: {exc}")

    if not is_local and conn.full_username and conn.password:
        try:
            sessions = _list_sessions_winrm(conn)
            return (sessions, "WinRM")
        except Exception as exc:
            errors.append(f"WinRM: {exc}")

    raise RuntimeError(" | ".join(errors) if errors else "No se pudieron listar sesiones.")


def send_remote_user_message(
    conn: ServerConnection,
    session_ids: list[int],
    target_username: str,
    title: str,
    message: str,
    timeout_sec: int = 0,
) -> tuple[bool, str]:
    """Sends a pop-up message to one or more remote Windows sessions.

    Cascade:
    - Localhost: native `WTSSendMessageW` -> `msg.exe`.
    - Remote hosts:
      1) WMI `Win32_Process.Create` local `WTSSendMessageW` (fast, works when AllowRemoteRPC=0 & WinRM closed).
      2) Native `WTSSendMessageW` over RPC (with IPC$ auth).
      3) WinRM remote `WTSSendMessageW`.
      4) `msg.exe` fallback (standard Windows title).
    """
    if not _IS_WINDOWS:
        return (False, "El envío de mensajes RDP solo está disponible en Windows.")

    clean_msg = (message or "").strip()
    if not clean_msg:
        return (False, "Escribí el mensaje antes de enviar.")
    clean_title = (title or "").strip() or "Mensaje del Administrador"

    is_local = _is_local_host(conn.host)
    resolved_ids = [int(s) for s in session_ids if int(s) >= 0]
    clean_user = (target_username or "").strip()

    if not resolved_ids:
        try:
            all_sessions, _src = list_remote_sessions(conn)
            if not clean_user or clean_user == "*":
                resolved_ids = [s.session_id for s in all_sessions]
            else:
                low_target = clean_user.split("\\")[-1].lower()
                resolved_ids = [
                    s.session_id
                    for s in all_sessions
                    if s.username.lower() == low_target or s.full_user.lower() == clean_user.lower()
                ]
        except Exception:
            resolved_ids = []

    errors: list[str] = []

    # Layer 1 (remote): WMI Win32_Process.Create -> local WTSSendMessageW (fast, exact custom title)
    if resolved_ids and not is_local:
        try:
            sent = _send_message_wmi(conn, resolved_ids, clean_title, clean_msg)
            if sent > 0:
                return (True, f"Mensaje enviado a {sent} sesión(es) vía WMI (con título personalizado).")
        except Exception as exc:
            errors.append(f"WMI: {exc}")

    # Direct WTS RPC (primary for localhost, fallback for remote)
    _ensure_ipc_auth(conn)
    if resolved_ids:
        try:
            sent, last_err = _send_message_wts(conn.host, resolved_ids, clean_title, clean_msg, timeout_sec=timeout_sec)
            if sent > 0:
                return (True, f"Mensaje enviado a {sent} sesión(es) vía WTS (con título personalizado).")
            if last_err:
                errors.append(f"WTS: {last_err}")
        except Exception as exc:
            errors.append(f"WTS: {exc}")

    # Layer 3 (remote): WinRM remote WTSSendMessageW (exact custom title)
    if resolved_ids and not is_local and conn.full_username and conn.password:
        try:
            sent = _send_message_winrm(conn, resolved_ids, clean_title, clean_msg)
            if sent > 0:
                return (True, f"Mensaje enviado a {sent} sesión(es) vía WinRM (con título personalizado).")
            errors.append("WinRM: WTSSendMessageW devolvió 0 sesiones enviadas.")
        except Exception as exc:
            errors.append(f"WinRM: {exc}")

    # Layer 4: msg.exe fallback (standard Windows title)
    try:
        msg_target = "*" if (not clean_user or clean_user == "*") else clean_user.split("\\")[-1]
        _send_message_msg_exe(conn.host, msg_target, clean_msg)
        return (True, "Mensaje enviado vía msg.exe (título estándar de Windows).")
    except Exception as exc:
        errors.append(f"msg.exe: {exc}")

    detail = " | ".join(e.splitlines()[0][:140] for e in errors)
    return (False, f"No se pudo enviar el mensaje. {detail}")


class ListRdpSessionsWorker(QThread):
    """Background worker that enumerates logged-in user sessions on the RDP server."""

    sessions_ready = Signal(list, str)  # list[RdpUserSession], source_label
    sessions_error = Signal(str)

    def __init__(self, conn: ServerConnection, parent=None) -> None:
        super().__init__(parent)
        self.conn = conn
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        try:
            sessions, src = list_remote_sessions(self.conn)
            if not self._stop_flag:
                self.sessions_ready.emit(sessions, src)
        except Exception as exc:
            if not self._stop_flag:
                self.sessions_error.emit(str(exc))


class SendRdpMessageWorker(QThread):
    """Background worker that sends a pop-up message to selected remote user sessions."""

    send_done = Signal(bool, str)

    def __init__(
        self,
        conn: ServerConnection,
        session_ids: list[int],
        target_username: str,
        title: str,
        message: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.conn = conn
        self.session_ids = list(session_ids)
        self.target_username = target_username
        self.title = title
        self.message = message
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        ok, detail = send_remote_user_message(
            conn=self.conn,
            session_ids=self.session_ids,
            target_username=self.target_username,
            title=self.title,
            message=self.message,
        )
        if not self._stop_flag:
            self.send_done.emit(ok, detail)
