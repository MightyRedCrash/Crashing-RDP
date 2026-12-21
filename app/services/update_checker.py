"""Agentless Windows Update & pending-reboot checker (WMI StdRegProv + WinRM offline WUA)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import base64
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import socket
import subprocess
import sys
import time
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
    status: str  # "pending" | "reboot" | "up_to_date" | "unknown" | "error" | "checking"
    pending_count: int = 0
    reboot_required: bool = False
    summary: str = ""
    detail: str = ""
    source: str = ""
    checked_at: str = ""
    titles: tuple[str, ...] = ()


def _format_titles_block(titles: tuple[str, ...]) -> str:
    if not titles:
        return ""
    shown = [f"• {t}" for t in titles[:12]]
    if len(titles) > 12:
        shown.append(f"• ... y {len(titles) - 12} más")
    return "\n" + "\n".join(shown)


def format_update_result(
    server_id: str,
    pending_count: int,
    reboot_required: bool,
    source: str,
    error_msg: str = "",
    verified_wua: bool = True,
    titles: Optional[list[str]] = None,
) -> UpdateCheckResult:
    ts = datetime.now().strftime("%H:%M:%S")
    clean_titles = tuple(str(t).strip() for t in (titles or []) if str(t).strip())
    if error_msg:
        return UpdateCheckResult(
            server_id=server_id,
            status="error",
            summary="> Windows Update: sin acceso",
            detail=error_msg,
            source=source,
            checked_at=ts,
        )
    t_block = _format_titles_block(clean_titles)
    if pending_count > 0 and reboot_required:
        return UpdateCheckResult(
            server_id=server_id,
            status="pending",
            pending_count=pending_count,
            reboot_required=True,
            summary=f"> Tiene {pending_count} actualización(es) pendiente(s) · reinicio req.",
            detail=f"{pending_count} actualización(es) pendiente(s) y reinicio pendiente ({source}, {ts}).{t_block}",
            source=source,
            checked_at=ts,
            titles=clean_titles,
        )
    if pending_count > 0:
        return UpdateCheckResult(
            server_id=server_id,
            status="pending",
            pending_count=pending_count,
            reboot_required=False,
            summary=f"> Tiene {pending_count} actualización(es) pendiente(s)",
            detail=f"{pending_count} actualización(es) pendiente(s) detectadas ({source}, {ts}).{t_block}",
            source=source,
            checked_at=ts,
            titles=clean_titles,
        )
    if reboot_required:
        return UpdateCheckResult(
            server_id=server_id,
            status="reboot",
            pending_count=0,
            reboot_required=True,
            summary="> Reinicio pendiente por actualizaciones",
            detail=f"Windows Update requiere reiniciar para completar cambios ({source}, {ts}).{t_block}",
            source=source,
            checked_at=ts,
            titles=clean_titles,
        )
    if not verified_wua:
        return UpdateCheckResult(
            server_id=server_id,
            status="unknown",
            pending_count=0,
            reboot_required=False,
            summary="> Sin reinicio pend. (WUA restringido)",
            detail=(
                f"No hay reinicio pendiente, pero WUA/WinRM no permitió listar actualizaciones "
                f"pendientes ({source}, {ts})."
            ),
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


def _wmi_get_dword(reg, key_path: str, value_name: str) -> Optional[int]:
    try:
        in_p = reg.Methods_("GetDWORDValue").InParameters.SpawnInstance_()
        in_p.hDefKey = _HKLM
        in_p.sSubKeyName = key_path
        in_p.sValueName = value_name
        out_p = reg.ExecMethod_("GetDWORDValue", in_p)
        if int(out_p.ReturnValue) == 0 and out_p.uValue is not None:
            return max(0, int(out_p.uValue))
    except Exception:
        pass
    return None


def _wmi_enum_values_count(reg, key_path: str) -> tuple[bool, int]:
    try:
        in_p = reg.Methods_("EnumValues").InParameters.SpawnInstance_()
        in_p.hDefKey = _HKLM
        in_p.sSubKeyName = key_path
        out_p = reg.ExecMethod_("EnumValues", in_p)
        if int(out_p.ReturnValue) == 0:
            names = out_p.sNames
            cnt = len(names) if names else 0
            return True, cnt
    except Exception:
        pass
    return False, 0


def _wmi_enum_keys_count(reg, key_path: str) -> tuple[bool, int]:
    try:
        in_p = reg.Methods_("EnumKey").InParameters.SpawnInstance_()
        in_p.hDefKey = _HKLM
        in_p.sSubKeyName = key_path
        out_p = reg.ExecMethod_("EnumKey", in_p)
        if int(out_p.ReturnValue) == 0:
            names = out_p.sNames
            cnt = len(names) if names else 0
            return True, cnt
    except Exception:
        pass
    return False, 0


def _connect_wmi_namespace(conn: ServerConnection, is_local: bool, namespace: str) -> tuple[Optional[object], str]:
    import win32com.client

    locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
    if is_local:
        try:
            return locator.ConnectServer(".", namespace), ""
        except Exception as exc:
            return None, str(exc)

    last_err = ""
    for usr, pwd, auth in _wmi_credential_variants(conn):
        try:
            s = locator.ConnectServer(
                conn.host,
                namespace,
                usr,
                pwd,
                "",
                auth,
                _WBEM_FLAG_CONNECT_USE_MAX_WAIT,
            )
            s.Security_.ImpersonationLevel = _WBEM_IMPERSONATION_IMPERSONATE
            s.Security_.AuthenticationLevel = _WBEM_AUTH_PKT_PRIVACY
            return s, ""
        except Exception as exc:
            last_err = str(exc)
    return None, last_err


def _check_wmi_registry_status(conn: ServerConnection, is_local: bool) -> tuple[bool, int, bool, bool, str]:
    """Queries root\\default:StdRegProv for pending update counts & reboot flags.

    Returns (ok, reg_pending_count, reboot_pending, uas_present, err).
    """
    if not _IS_WINDOWS:
        return False, 0, False, False, "Solo Windows"
    try:
        svc, last_err = _connect_wmi_namespace(conn, is_local, "root\\default")
        if svc is None:
            return False, 0, False, False, last_err or "WMI StdRegProv inaccesible"

        reg = svc.Get("StdRegProv")
        reboot_req = False
        for key_path in (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
        ):
            exists, _cnt = _wmi_enum_values_count(reg, key_path)
            if exists:
                reboot_req = True
                break

        reg_pending = 0
        uas_present = False

        uas_cnt = _wmi_get_dword(
            reg,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\UAS",
            "UpdateCount",
        )
        if uas_cnt is not None:
            uas_present = True
            reg_pending = max(reg_pending, uas_cnt)

        for vname in ("UpdateCount", "PendingUpdates", "PendingUpdatesCount"):
            ux_cnt = _wmi_get_dword(
                reg,
                r"SOFTWARE\Microsoft\WindowsUpdate\UX\StateVariables",
                vname,
            )
            if ux_cnt is not None:
                reg_pending = max(reg_pending, ux_cnt)

        _sp_ok, sp_cnt = _wmi_enum_keys_count(
            reg,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Services\Pending",
        )
        if sp_cnt > 0:
            reg_pending = max(reg_pending, sp_cnt)

        _cr_ok, cr_cnt = _wmi_enum_values_count(
            reg,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\CommitRequired",
        )
        if cr_cnt > 0:
            reg_pending = max(reg_pending, cr_cnt)

        _pk_ok, pk_cnt = _wmi_enum_values_count(
            reg,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\PackagesPending",
        )
        if pk_cnt > 0:
            reg_pending = max(reg_pending, pk_cnt)

        return True, reg_pending, reboot_req, uas_present, ""
    except Exception as exc:
        return False, 0, False, False, str(exc)


def _decode_titles_b64(b64_val: str) -> list[str]:
    raw = (b64_val or "").strip()
    if not raw:
        return []
    try:
        txt = base64.b64decode(raw).decode("utf-8", errors="replace")
        return [ln.strip() for ln in txt.splitlines() if ln.strip()]
    except Exception:
        return []


def _check_wmi_wu_operations(conn: ServerConnection, is_local: bool) -> Optional[tuple[int, list[str]]]:
    """Queries root\\Microsoft\\Windows\\WindowsUpdate MSFT_WUOperations.ScanForUpdates over WMI (Server 2016-2025)."""
    if not _IS_WINDOWS:
        return None
    try:
        svc, _err = _connect_wmi_namespace(conn, is_local, r"root\Microsoft\Windows\WindowsUpdate")
        if svc is None:
            return None
        wu_cls = svc.Get("MSFT_WUOperations")
        in_p = wu_cls.Methods_("ScanForUpdates").InParameters.SpawnInstance_()
        in_p.SearchCriteria = "IsInstalled=0 and IsHidden=0"
        out_p = wu_cls.ExecMethod_("ScanForUpdates", in_p)
        if out_p is None:
            return None
        updates = getattr(out_p, "Updates", None)
        if updates is None:
            return 0, []
        titles: list[str] = []
        count = 0
        for u in updates:
            count += 1
            t = str(getattr(u, "Title", "") or "").strip()
            if t:
                titles.append(t)
        return max(0, count), titles
    except Exception:
        return None


def _parse_ps_wua_output(lines: list[str]) -> Optional[tuple[int, int, bool, str, list[str]]]:
    for line in reversed(lines):
        if "|" not in line:
            continue
        parts = line.strip().split("|")
        if len(parts) >= 5:
            try:
                wua_cnt = int(parts[0])
                reg_cnt = max(0, int(parts[1]))
                rb = bool(int(parts[2]))
                src = parts[3].strip() or "WUA"
                titles = _decode_titles_b64(parts[4])
                return wua_cnt, reg_cnt, rb, src, titles
            except ValueError:
                continue
        if len(parts) >= 4:
            try:
                wua_cnt = int(parts[0])
                reg_cnt = max(0, int(parts[1]))
                rb = bool(int(parts[2]))
                src = parts[3].strip() or "WUA"
                return wua_cnt, reg_cnt, rb, src, []
            except ValueError:
                continue
        if len(parts) == 2:
            try:
                return int(parts[0]), 0, bool(int(parts[1])), "WUA", []
            except ValueError:
                continue
    return None


def _query_ps_wua_cache(conn: ServerConnection, is_local: bool) -> Optional[tuple[int, int, bool, str, list[str]]]:
    """Queries MSFT_WUOperations, offline WUA COM (with SYSTEM 1-shot task bypass for Server 2012-2025), and registry."""
    inner_ps = (
        "$ErrorActionPreference='SilentlyContinue';"
        "$rb=[int]((Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired') "
        "-or (Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending'));"
        "$reg=0;"
        "$u=(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\UAS' -Name UpdateCount -EA SilentlyContinue).UpdateCount;"
        "if($null -ne $u -and [int]$u -gt $reg){$reg=[int]$u};"
        "$ux=Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\StateVariables' -EA SilentlyContinue;"
        "foreach($vn in @('UpdateCount','PendingUpdates','PendingUpdatesCount')){if($ux -and $null -ne $ux.$vn -and [int]$ux.$vn -gt $reg){$reg=[int]$ux.$vn}};"
        "$sp=@(Get-ChildItem -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Services\\Pending' -EA SilentlyContinue).Count;"
        "if($sp -gt $reg){$reg=$sp};"
        "$cr=Get-Item -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\CommitRequired' -EA SilentlyContinue;"
        "if($cr -and $cr.ValueCount -gt $reg){$reg=$cr.ValueCount};"
        "$pk=Get-Item -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\PackagesPending' -EA SilentlyContinue;"
        "if($pk -and $pk.ValueCount -gt $reg){$reg=$pk.ValueCount};"
        "$wua=-1;$src='Registro';$titles=@();"
        "try{$r=Invoke-CimMethod -Namespace 'root/Microsoft/Windows/WindowsUpdate' -ClassName MSFT_WUOperations -MethodName ScanForUpdates -Arguments @{SearchCriteria='IsInstalled=0 and IsHidden=0'} -EA Stop;"
        "$us=@($r.Updates);$wua=$us.Count;$titles=@($us|ForEach-Object{$_.Title}|Where-Object{$_});$src='MSFT_WUOperations'}catch{};"
        "if($wua -lt 0){try{$sess=New-Object -ComObject Microsoft.Update.Session;"
        "$srch=$sess.CreateUpdateSearcher();$srch.Online=$false;"
        "$res=$srch.Search('IsInstalled=0 and IsHidden=0');"
        "$wua=$res.Updates.Count;$titles=@($res.Updates|ForEach-Object{$_.Title}|Where-Object{$_});$src='WUA'}catch{}};"
        "if($wua -lt 0){try{"
        "$q='C:\\Windows\\Temp\\crdp_wu_q.ps1';$o='C:\\Windows\\Temp\\crdp_wu_res.txt';$tn='CrashingRDP_WUCheck';"
        "Remove-Item $o -Force -EA SilentlyContinue;"
        "$sc='$s=New-Object -ComObject Microsoft.Update.Session;$r=$s.CreateUpdateSearcher();$r.Online=$false;$x=$r.Search(\"IsInstalled=0 and IsHidden=0\");$t=@($x.Updates|ForEach-Object{$_.Title}|Where-Object{$_});$b=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($t -join \"`n\")));\"$($x.Updates.Count)|$b\"|Set-Content -LiteralPath \"C:\\Windows\\Temp\\crdp_wu_res.txt\" -Encoding ASCII';"
        "Set-Content -LiteralPath $q -Value $sc -Encoding ASCII;"
        "schtasks.exe /Create /TN $tn /RU SYSTEM /SC ONCE /ST 00:00 /TR \"powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $q\" /F | Out-Null;"
        "schtasks.exe /Run /TN $tn | Out-Null;"
        "$lim=(Get-Date).AddSeconds(6);while((Get-Date) -lt $lim -and -not (Test-Path $o)){Start-Sleep -Milliseconds 250};"
        "if(Test-Path $o){$ln=(Get-Content $o -Raw).Trim();$ps=$ln.Split('|',2);$wua=[int]$ps[0];$src='WUA (SYSTEM)';if($ps.Length -gt 1 -and $ps[1]){$titles=@([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($ps[1])) -split \"`n\"|Where-Object{$_})}}"
        "}catch{}finally{schtasks.exe /Delete /TN 'CrashingRDP_WUCheck' /F 2>$null|Out-Null;Remove-Item 'C:\\Windows\\Temp\\crdp_wu_q.ps1','C:\\Windows\\Temp\\crdp_wu_res.txt' -Force -EA SilentlyContinue}};"
        "$tb=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($titles -join \"`n\")));"
        "Write-Output \"$wua|$reg|$rb|$src|$tb\""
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
                read_timeout_sec=16,
                operation_timeout_sec=14,
            )
            r = sess.run_ps(inner_ps)
            if r.status_code != 0:
                return None
            out = (r.std_out or b"").decode("utf-8", errors="replace").strip().splitlines()
            return _parse_ps_wua_output(out)
        except Exception:
            return None
    if is_local:
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", inner_ps]
    else:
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
            timeout=16,
            creationflags=_CREATE_NO_WINDOW,
        )
        if proc.returncode == 0 and "|" in proc.stdout:
            return _parse_ps_wua_output(proc.stdout.splitlines())
    except Exception:
        pass
    return None


def _query_wmi_system_task_wua(conn: ServerConnection, is_local: bool) -> Optional[tuple[int, list[str]]]:
    """Server 2012/2012 R2+ fallback: runs offline WUA via 1-shot SYSTEM scheduled task over WMI + SMB (no WinRM needed)."""
    if not _IS_WINDOWS or is_local:
        return None
    host = (conn.host or "").strip()
    if not host or not _tcp_open(host, 445, 0.35):
        return None
    try:
        from app.services.rdp_file_transfer import authenticate_smb_share

        if conn.username and conn.password:
            authenticate_smb_share(host, conn.username, conn.domain, conn.password)
        temp_unc = Path(f"\\\\{host}\\C$\\Windows\\Temp")
        if not temp_unc.is_dir():
            return None

        q_unc = temp_unc / "crdp_wu_q.ps1"
        r_unc = temp_unc / "crdp_wu_res.txt"
        q_local = r"C:\Windows\Temp\crdp_wu_q.ps1"
        r_local = r"C:\Windows\Temp\crdp_wu_res.txt"
        tn = "CrashingRDP_WUCheck"

        script = (
            "$ErrorActionPreference='SilentlyContinue'\r\n"
            "$s=New-Object -ComObject Microsoft.Update.Session\r\n"
            "$r=$s.CreateUpdateSearcher()\r\n"
            "$r.Online=$false\r\n"
            "$x=$r.Search(\"IsInstalled=0 and IsHidden=0\")\r\n"
            "$t=@($x.Updates|ForEach-Object{$_.Title}|Where-Object{$_})\r\n"
            "$b=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($t -join \"`n\")))\r\n"
            f"\"$($x.Updates.Count)|$b\" | Set-Content -LiteralPath '{r_local}' -Encoding ASCII\r\n"
        )
        svc, _err = _connect_wmi_namespace(conn, False, r"root\cimv2")
        if svc is None:
            return None
        proc_cls = svc.Get("Win32_Process")

        try:
            r_unc.unlink(missing_ok=True)
            q_unc.write_text(script, encoding="ascii")

            create_cmd = (
                f'schtasks.exe /Create /TN {tn} /RU SYSTEM /SC ONCE /ST 00:00 '
                f'/TR "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File {q_local}" /F'
            )
            proc_cls.Create(create_cmd)
            time.sleep(0.25)
            proc_cls.Create(f"schtasks.exe /Run /TN {tn}")

            deadline = time.monotonic() + 6.5
            while time.monotonic() < deadline:
                if r_unc.is_file():
                    raw = r_unc.read_text(encoding="ascii", errors="replace").strip()
                    if "|" in raw:
                        cnt_s, b64_s = raw.split("|", 1)
                        return max(0, int(cnt_s.strip())), _decode_titles_b64(b64_s)
                time.sleep(0.25)
        finally:
            try:
                proc_cls.Create(f"schtasks.exe /Delete /TN {tn} /F")
            except Exception:
                pass
            for fp in (q_unc, r_unc):
                try:
                    fp.unlink(missing_ok=True)
                except OSError:
                    pass
    except Exception:
        return None
    return None


def check_windows_updates_for_server(conn: ServerConnection) -> UpdateCheckResult:
    """Detects pending Windows updates / required reboot across Server 2012-2025 without opening RDP."""
    host = (conn.host or "").strip()
    if not host:
        return format_update_result(conn.id, 0, False, "", error_msg="Host vacío")

    local = _is_local_host(host)
    if not local:
        has_wmi = _tcp_open(host, 135, 0.35)
        has_winrm = _tcp_open(host, 5985, 0.35)
        if not has_wmi and not has_winrm:
            return format_update_result(
                conn.id, 0, False, "TCP", error_msg="Sin conexión en puertos WMI/WinRM (135/5985)"
            )
    else:
        has_wmi = True
        has_winrm = True

    wmi_ok = False
    wmi_reg_pending = 0
    wmi_reboot = False
    uas_present = False
    wmi_err = ""
    if has_wmi:
        wmi_ok, wmi_reg_pending, wmi_reboot, uas_present, wmi_err = _check_wmi_registry_status(conn, local)

    wmi_wu_cnt: Optional[int] = None
    titles: list[str] = []
    if has_wmi:
        wmi_wu = _check_wmi_wu_operations(conn, local)
        if wmi_wu is not None:
            wmi_wu_cnt, titles = wmi_wu

    ps_wua_cnt = -1
    ps_reg_pending = 0
    ps_reboot = False
    ps_src = ""
    ps_titles: list[str] = []
    if has_winrm and (wmi_wu_cnt is None):
        wua = _query_ps_wua_cache(conn, local)
        if wua is not None:
            ps_wua_cnt, ps_reg_pending, ps_reboot, ps_src, ps_titles = wua

    sys_task_cnt: Optional[int] = None
    sys_task_titles: list[str] = []
    if has_wmi and (wmi_wu_cnt is None) and (ps_wua_cnt < 0) and not local:
        st_res = _query_wmi_system_task_wua(conn, local)
        if st_res is not None:
            sys_task_cnt, sys_task_titles = st_res

    if not wmi_ok and wmi_wu_cnt is None and not ps_src and sys_task_cnt is None:
        return format_update_result(
            conn.id,
            0,
            False,
            "WMI/WinRM",
            error_msg=(wmi_err.splitlines()[0][:110] if wmi_err else "No se pudo consultar Windows Update"),
        )

    pending_count = max(
        0,
        wmi_reg_pending,
        ps_reg_pending,
        ps_wua_cnt if ps_wua_cnt >= 0 else 0,
        wmi_wu_cnt or 0,
        sys_task_cnt or 0,
    )
    reboot_req = wmi_reboot or ps_reboot
    wua_verified = (wmi_wu_cnt is not None) or (ps_wua_cnt >= 0) or (sys_task_cnt is not None) or uas_present
    final_titles = titles or ps_titles or sys_task_titles

    if wmi_wu_cnt is not None:
        source = "MSFT_WUOperations"
    elif ps_wua_cnt >= 0:
        source = f"{ps_src} + Registro" if ps_src else "WUA + Registro"
    elif sys_task_cnt is not None:
        source = "WUA (SYSTEM / Server 2012+)"
    elif uas_present:
        source = "WMI UAS + Registro"
    else:
        source = "WMI StdRegProv"

    return format_update_result(
        conn.id,
        pending_count,
        reboot_req,
        source,
        verified_wua=wua_verified,
        titles=final_titles,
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
