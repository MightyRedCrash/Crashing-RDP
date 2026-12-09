"""Agentless Windows Update & pending-reboot checker (WMI StdRegProv + WinRM offline WUA)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
import socket
import subprocess
import sys
from typing import Optional

from PySide6.QtCore import QThread, Signal

from app.core.models import ServerConnection
from app.services.monitor_service import (
    _IS_WINDOWS,
    _WBEM_AUTH_PKT_PRIVACY,
    _WBEM_FLAG_CONNECT_USE_MAX_WAIT,
    _WBEM_IMPERSONATION_IMPERSONATE,
    _is_local_host,
    _wmi_credential_variants,
)

_HKLM = 0x80000002
_CREATE_NO_WINDOW = 0x08000000 if _IS_WINDOWS else 0


@dataclass
class UpdateCheckResult:
    server_id: str
    status: str  # "pending" | "reboot" | "up_to_date" | "error" | "checking"
    pending_count: int = 0
    reboot_required: bool = False
    summary: str = ""
    detail: str = ""
    source: str = ""
    checked_at: str = ""


def format_update_result(
    server_id: str,
    pending_count: int,
    reboot_required: bool,
    source: str,
    error_msg: str = "",
) -> UpdateCheckResult:
    ts = datetime.now().strftime("%H:%M:%S")
    if error_msg:
        return UpdateCheckResult(
            server_id=server_id,
            status="error",
            summary="> Windows Update: sin acceso",
            detail=error_msg,
            source=source,
            checked_at=ts,
        )
    if pending_count > 0 and reboot_required:
        return UpdateCheckResult(
            server_id=server_id,
            status="pending",
            pending_count=pending_count,
            reboot_required=True,
            summary=f"> Tiene {pending_count} actualización(es) pendiente(s) · reinicio req.",
            detail=f"{pending_count} actualización(es) pendiente(s) y reinicio pendiente ({source}, {ts}).",
            source=source,
            checked_at=ts,
        )
    if pending_count > 0:
        return UpdateCheckResult(
            server_id=server_id,
            status="pending",
            pending_count=pending_count,
            reboot_required=False,
            summary=f"> Tiene {pending_count} actualización(es) pendiente(s)",
            detail=f"{pending_count} actualización(es) pendiente(s) detectadas ({source}, {ts}).",
            source=source,
            checked_at=ts,
        )
    if reboot_required:
        return UpdateCheckResult(
            server_id=server_id,
            status="reboot",
            pending_count=0,
            reboot_required=True,
            summary="> Reinicio pendiente por actualizaciones",
            detail=f"Windows Update requiere reiniciar para completar cambios ({source}, {ts}).",
            source=source,
            checked_at=ts,
        )
    return UpdateCheckResult(
        server_id=server_id,
        status="up_to_date",
        pending_count=0,
        reboot_required=False,
        summary="> Sin actualizaciones pendientes",
        detail=f"Sin actualizaciones ni reinicio pendientes ({source}, {ts}).",
        source=source,
        checked_at=ts,
    )


def _tcp_open(host: str, port: int, timeout_sec: float = 0.35) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_sec)
    try:
        return sock.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _check_wmi_reboot_pending(conn: ServerConnection, is_local: bool) -> tuple[bool, bool, str]:
    """Queries root\\default:StdRegProv for RebootRequired / RebootPending. Returns (ok, reboot_pending, err)."""
    if not _IS_WINDOWS:
        return False, False, "Solo Windows"
    try:
        import win32com.client

        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        svc = None
        last_err = ""
        if is_local:
            svc = locator.ConnectServer(".", "root\\default")
        else:
            for usr, pwd, auth in _wmi_credential_variants(conn):
                try:
                    s = locator.ConnectServer(
                        conn.host,
                        "root\\default",
                        usr,
                        pwd,
                        "",
                        auth,
                        _WBEM_FLAG_CONNECT_USE_MAX_WAIT,
                    )
                    s.Security_.ImpersonationLevel = _WBEM_IMPERSONATION_IMPERSONATE
                    s.Security_.AuthenticationLevel = _WBEM_AUTH_PKT_PRIVACY
                    svc = s
                    break
                except Exception as exc:
                    last_err = str(exc)
        if svc is None:
            return False, False, last_err or "WMI StdRegProv inaccesible"

        reg = svc.Get("StdRegProv")
        reboot_req = False
        for key_path in (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
        ):
            in_params = reg.Methods_("EnumValues").InParameters.SpawnInstance_()
            in_params.hDefKey = _HKLM
            in_params.sSubKeyName = key_path
            out_params = reg.ExecMethod_("EnumValues", in_params)
            if int(out_params.ReturnValue) == 0:
                reboot_req = True
                break
        return True, reboot_req, ""
    except Exception as exc:
        return False, False, str(exc)


def _query_ps_wua_cache(conn: ServerConnection, is_local: bool) -> Optional[tuple[int, bool]]:
    """Queries offline Microsoft.Update.Session searcher count (never blocks online WU) via local/WinRM PS."""
    inner_ps = (
        "$ErrorActionPreference='SilentlyContinue';"
        "$rb=[int]((Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired') "
        "-or (Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending'));"
        "$cnt=0;try{$sess=New-Object -ComObject Microsoft.Update.Session;"
        "$srch=$sess.CreateUpdateSearcher();$srch.Online=$false;"
        "$cnt=($srch.Search(\"IsInstalled=0 and IsHidden=0 and Type='Software'\")).Updates.Count}catch{};"
        "Write-Output \"$cnt|$rb\""
    )
    if not _IS_WINDOWS:
        if is_local:
            return None
        try:
            import winrm
        except ImportError:
            return None
        try:
            sess = winrm.Session(
                f"http://{conn.host}:5985/wsman",
                auth=(conn.full_username, conn.password),
                transport="ntlm",
                read_timeout_sec=10,
                operation_timeout_sec=8,
            )
            r = sess.run_ps(inner_ps)
            if r.status_code != 0:
                return None
            out = (r.std_out or b"").decode("utf-8", errors="replace").strip().splitlines()
            for line in reversed(out):
                if "|" in line:
                    c_s, r_s = line.strip().split("|", 1)
                    return int(c_s), bool(int(r_s))
        except Exception:
            return None
        return None
    if is_local:
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", inner_ps]
    else:
        import base64

        user = (conn.full_username or "").replace("'", "''")
        pwd = (conn.password or "").replace("'", "''")
        host = conn.host.replace("'", "''")
        inner_b64 = base64.b64encode(inner_ps.encode("utf-16le")).decode("ascii")
        outer_ps = (
            f"$pw=ConvertTo-SecureString '{pwd}' -AsPlainText -Force;"
            f"$cr=New-Object System.Management.Automation.PSCredential('{user}',$pw);"
            f"Invoke-Command -ComputerName '{host}' -Credential $cr -ScriptBlock {{ "
            f"& powershell -NoProfile -NonInteractive -EncodedCommand '{inner_b64}' }}"
        ) if (user and pwd) else (
            f"Invoke-Command -ComputerName '{host}' -ScriptBlock {{ "
            f"& powershell -NoProfile -NonInteractive -EncodedCommand '{inner_b64}' }}"
        )
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", outer_ps]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=9,
            creationflags=_CREATE_NO_WINDOW,
        )
        if proc.returncode == 0 and "|" in proc.stdout:
            last_line = [ln.strip() for ln in proc.stdout.splitlines() if "|" in ln][-1]
            c_s, r_s = last_line.split("|", 1)
            return max(0, int(c_s)), bool(int(r_s))
    except Exception:
        pass
    return None


def check_windows_updates_for_server(conn: ServerConnection) -> UpdateCheckResult:
    """Detects pending Windows updates / required reboot without opening an RDP session."""
    host = (conn.host or "").strip()
    if not host:
        return format_update_result(conn.id, 0, False, "", error_msg="Host vacío")

    local = _is_local_host(host)
    if not local:
        has_wmi = _tcp_open(host, 135, 0.35)
        has_winrm = _tcp_open(host, 5985, 0.35)
        if not has_wmi and not has_winrm:
            return format_update_result(conn.id, 0, False, "TCP", error_msg="Sin conexión en puertos WMI/WinRM (135/5985)")
    else:
        has_wmi = True
        has_winrm = True

    reboot_req = False
    wmi_ok = False
    wmi_err = ""
    if has_wmi:
        wmi_ok, reboot_req, wmi_err = _check_wmi_reboot_pending(conn, local)

    if has_winrm:
        wua = _query_ps_wua_cache(conn, local)
        if wua is not None:
            cnt, ps_reboot = wua
            return format_update_result(conn.id, cnt, reboot_req or ps_reboot, "WUA + Registro")

    if wmi_ok:
        return format_update_result(conn.id, 0, reboot_req, "WMI StdRegProv")

    return format_update_result(
        conn.id,
        0,
        False,
        "WMI/WinRM",
        error_msg=(wmi_err.splitlines()[0][:110] if wmi_err else "No se pudo consultar Windows Update"),
    )


class BatchWindowsUpdateWorker(QThread):
    """Background batch checker polling Windows Update status across multiple server cards."""

    update_result = Signal(str, object)  # server_id, UpdateCheckResult
    batch_finished = Signal()

    def __init__(self, connections: list[ServerConnection], max_workers: int = 4, parent=None) -> None:
        super().__init__(parent)
        self.connections = [c for c in connections if (c.host or "").strip()]
        self.max_workers = max(1, max_workers)
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def _run_one(self, conn: ServerConnection) -> UpdateCheckResult:
        if self._stop_flag:
            return format_update_result(conn.id, 0, False, "", error_msg="Cancelado")
        com_inited = False
        if _IS_WINDOWS:
            try:
                import pythoncom

                pythoncom.CoInitialize()
                com_inited = True
            except Exception:
                com_inited = False
        try:
            return check_windows_updates_for_server(conn)
        finally:
            if com_inited:
                try:
                    import pythoncom

                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def run(self) -> None:
        if not self.connections:
            self.batch_finished.emit()
            return

        pool = ThreadPoolExecutor(max_workers=min(self.max_workers, len(self.connections)))
        try:
            futures = {pool.submit(self._run_one, c): c for c in self.connections}
            for fut in as_completed(futures):
                if self._stop_flag:
                    break
                conn = futures[fut]
                try:
                    res = fut.result()
                except Exception as exc:
                    res = format_update_result(conn.id, 0, False, "Error", error_msg=str(exc)[:90])
                if self._stop_flag:
                    break
                self.update_result.emit(conn.id, res)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        if not self._stop_flag:
            self.batch_finished.emit()
