"""Cross-platform agentless server monitoring (CPU, RAM, Disks, RX/TX Network).

- Local host: psutil on Windows, Linux, and macOS.
- Remote Windows servers from Windows: hardened WMI/DCOM (PktPrivacy + ntlmdomain) + PowerShell CIM/WinRM.
- Remote Windows servers from Linux/macOS: pure-Python pywinrm (WinRM HTTP 5985 / HTTPS 5986, NTLM & Basic)
  + PowerShell Core (pwsh) fallback if available.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import threading
import time
from typing import Optional

import psutil
from PySide6.QtCore import QThread, Signal

from app.core.models import DiskMetric, ServerConnection, SystemMetrics

_IS_WINDOWS = sys.platform == "win32"
_IS_MACOS = sys.platform == "darwin"

_NET_LOCK = threading.Lock()
_LOCAL_NET_PREV_BY_SCOPE: dict[str, tuple[float, int, int]] = {}

_WBEM_FLAG_CONNECT_USE_MAX_WAIT = 0x80
_WBEM_IMPERSONATION_IMPERSONATE = 3
_WBEM_AUTH_PKT_PRIVACY = 6  # Required since Windows KB5004442 DCOM Hardening


def _is_local_host(host: str) -> bool:
    h = host.strip().lower()
    if h in {"localhost", "127.0.0.1", "::1", "."}:
        return True
    try:
        local_name = socket.gethostname().lower()
        if h == local_name or h == socket.getfqdn().lower():
            return True
    except Exception:
        pass
    return False


def _format_uptime(seconds: float) -> str:
    secs = max(0, int(seconds))
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins, _ = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{mins}m")
    return " ".join(parts)


def _parse_wmi_clock(wmi_dt: str) -> str:
    """Extracts 'HH:MM:SS' from WMI CIM_DATETIME 'YYYYMMDDHHMMSS.ffffff+TZ'."""
    if not wmi_dt or len(wmi_dt) < 14:
        return ""
    try:
        return datetime.strptime(wmi_dt[:14], "%Y%m%d%H%M%S").strftime("%H:%M:%S")
    except Exception:
        return ""


def _parse_wmi_datetime(wmi_dt: str, now_wmi: str = "") -> str:
    """Converts WMI CIM_DATETIME 'YYYYMMDDHHMMSS.ffffff+TZ' to uptime string."""
    if not wmi_dt or len(wmi_dt) < 14:
        return "N/D"
    try:
        boot_dt = datetime.strptime(wmi_dt[:14], "%Y%m%d%H%M%S")
        ref_dt = (
            datetime.strptime(now_wmi[:14], "%Y%m%d%H%M%S")
            if now_wmi and len(now_wmi) >= 14
            else datetime.now()
        )
        delta = (ref_dt - boot_dt).total_seconds()
        return _format_uptime(delta)
    except Exception:
        return "N/D"


def _wmi_credential_variants(conn: ServerConnection) -> list[tuple[Optional[str], Optional[str], str]]:
    """Builds (user, password, authority) variants for both domain-joined and workgroup PCs."""
    pwd = conn.password or None
    raw_user = (conn.full_username or "").strip()
    if not raw_user or not pwd:
        return [(None, None, "")]

    variants: list[tuple[Optional[str], Optional[str], str]] = []
    if "\\" in raw_user:
        dom, usr = raw_user.split("\\", 1)
        dom, usr = dom.strip(), usr.strip()
        variants.append((usr, pwd, f"ntlmdomain:{dom}"))
        variants.append((raw_user, pwd, ""))
    elif "@" in raw_user:
        usr, dom = raw_user.split("@", 1)
        usr, dom = usr.strip(), dom.strip()
        variants.append((raw_user, pwd, ""))
        if dom:
            short_dom = dom.split(".")[0]
            variants.append((usr, pwd, f"ntlmdomain:{dom}"))
            if short_dom and short_dom != dom:
                variants.append((usr, pwd, f"ntlmdomain:{short_dom}"))
    else:
        variants.append((raw_user, pwd, ""))
        variants.append((f"{conn.host}\\{raw_user}", pwd, ""))

    return variants


def _local_os_and_cpu() -> tuple[str, str, str]:
    """Returns (source_label, os_caption, cpu_name) for Windows, Linux, or macOS."""
    if _IS_WINDOWS:
        os_caption = f"Windows {platform.release()}"
        cpu_name = platform.processor() or "Procesador"
        try:
            import pythoncom
            import win32com.client

            def _com_op():
                nonlocal os_caption, cpu_name
                locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
                svc = locator.ConnectServer(".", "root\\cimv2")
                for item in svc.ExecQuery("SELECT Caption FROM Win32_OperatingSystem"):
                    os_caption = str(item.Caption).strip()
                    break
                for item in svc.ExecQuery("SELECT Name FROM Win32_Processor"):
                    cpu_name = str(item.Name).strip()
                    break
            pythoncom.CoInitialize()
            try:
                _com_op()
            finally:
                pythoncom.CoUninitialize()
        except Exception:
            pass
        return "Local (Windows nativo)", os_caption, cpu_name

    if _IS_MACOS:
        ver = platform.mac_ver()[0]
        os_caption = f"macOS {ver}" if ver else "macOS"
        cpu_name = platform.processor() or platform.machine() or "Apple Silicon"
        try:
            proc = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                cpu_name = proc.stdout.strip()
        except Exception:
            pass
        return "Local (macOS nativo)", os_caption, cpu_name

    # Linux
    os_caption = f"Linux {platform.release()}"
    os_rel = Path("/etc/os-release")
    if os_rel.exists():
        try:
            for line in os_rel.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("PRETTY_NAME="):
                    os_caption = line.split("=", 1)[1].strip().strip('"')
                    break
        except OSError:
            pass

    cpu_name = platform.processor() or platform.machine() or "CPU"
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        try:
            for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lower().startswith("model name") and ":" in line:
                    cpu_name = line.split(":", 1)[1].strip()
                    break
        except OSError:
            pass
    return "Local (Linux nativo)", os_caption, cpu_name


def _should_skip_partition(part) -> bool:
    if "cdrom" in part.opts or not part.fstype:
        return True
    if _IS_WINDOWS:
        return False
    fs = part.fstype.lower()
    mp = part.mountpoint
    if fs in {"squashfs", "tmpfs", "devtmpfs", "overlay", "autofs", "devfs", "proc", "sysfs", "cgroup2"}:
        return True
    if mp.startswith(("/snap/", "/boot/efi", "/run/", "/sys/", "/proc/")):
        return True
    if _IS_MACOS and mp.startswith("/System/Volumes/") and mp != "/System/Volumes/Data":
        return True
    return False


def collect_local_metrics(host: str, scope: str = "default") -> SystemMetrics:
    """Collects instant metrics (CPU, RAM, Disks, RX/TX Network) from the local host."""
    n0 = psutil.net_io_counters()
    t0 = time.monotonic()
    cpu_pct = psutil.cpu_percent(interval=0.25)
    n1 = psutil.net_io_counters()
    t1 = time.monotonic()

    rx_kbps = 0.0
    tx_kbps = 0.0
    if n0 is not None and n1 is not None:
        with _NET_LOCK:
            prev = _LOCAL_NET_PREV_BY_SCOPE.get(scope)
            if prev is not None and (t1 - prev[0]) >= 0.4:
                dt = max(0.1, t1 - prev[0])
                rx_kbps = max(0.0, (n1.bytes_recv - prev[1]) / dt / 1024.0)
                tx_kbps = max(0.0, (n1.bytes_sent - prev[2]) / dt / 1024.0)
            else:
                dt = max(0.1, t1 - t0)
                rx_kbps = max(0.0, (n1.bytes_recv - n0.bytes_recv) / dt / 1024.0)
                tx_kbps = max(0.0, (n1.bytes_sent - n0.bytes_sent) / dt / 1024.0)
            _LOCAL_NET_PREV_BY_SCOPE[scope] = (t1, n1.bytes_recv, n1.bytes_sent)

    vm = psutil.virtual_memory()
    boot_ts = psutil.boot_time()

    disks: list[DiskMetric] = []
    seen_mounts: set[str] = set()
    for part in psutil.disk_partitions(all=False):
        if _should_skip_partition(part):
            continue
        if part.mountpoint in seen_mounts:
            continue
        seen_mounts.add(part.mountpoint)
        try:
            usage = psutil.disk_usage(part.mountpoint)
            if usage.total <= 0:
                continue
            dev_label = part.device.rstrip("\\") if _IS_WINDOWS else part.mountpoint
            disks.append(
                DiskMetric(
                    device=dev_label,
                    label=part.fstype,
                    total_gb=round(usage.total / (1024**3), 2),
                    used_gb=round(usage.used / (1024**3), 2),
                    free_gb=round(usage.free / (1024**3), 2),
                    percent=round(usage.percent, 1),
                )
            )
        except OSError:
            continue

    source_lbl, os_caption, cpu_name = _local_os_and_cpu()

    return SystemMetrics(
        host=host,
        source=source_lbl,
        hostname=socket.gethostname(),
        os_name=os_caption,
        uptime_str=_format_uptime(time.time() - boot_ts),
        server_time=datetime.now().strftime("%H:%M:%S"),
        cpu_name=cpu_name,
        cpu_cores=psutil.cpu_count(logical=False) or 0,
        cpu_logical=psutil.cpu_count(logical=True) or 0,
        cpu_percent=round(cpu_pct, 1),
        ram_total_gb=round(vm.total / (1024**3), 2),
        ram_used_gb=round(vm.used / (1024**3), 2),
        ram_free_gb=round(vm.available / (1024**3), 2),
        ram_percent=round(vm.percent, 1),
        net_rx_kbps=round(rx_kbps, 2),
        net_tx_kbps=round(tx_kbps, 2),
        disks=disks,
    )


def _metrics_from_json_payload(host: str, data: dict, default_source: str) -> SystemMetrics:
    total_kb = float(data.get("ram_total_kb", 0))
    free_kb = float(data.get("ram_free_kb", 0))
    used_kb = max(0.0, total_kb - free_kb)
    ram_total_gb = round(total_kb / (1024**2), 2)
    ram_free_gb = round(free_kb / (1024**2), 2)
    ram_used_gb = round(used_kb / (1024**2), 2)
    ram_percent = round((used_kb / total_kb) * 100.0, 1) if total_kb > 0 else 0.0

    disks: list[DiskMetric] = []
    raw_disks = data.get("disks", [])
    if isinstance(raw_disks, dict):
        raw_disks = [raw_disks]
    for d in raw_disks:
        total_b = float(d.get("size", 0))
        free_b = float(d.get("free", 0))
        if total_b <= 0:
            continue
        used_b = max(0.0, total_b - free_b)
        disks.append(
            DiskMetric(
                device=str(d.get("device", "")),
                label=str(d.get("label", "Local")),
                total_gb=round(total_b / (1024**3), 2),
                used_gb=round(used_b / (1024**3), 2),
                free_gb=round(free_b / (1024**3), 2),
                percent=round((used_b / total_b) * 100.0, 1),
            )
        )

    return SystemMetrics(
        host=host,
        source=str(data.get("proto") or default_source),
        hostname=str(data.get("hostname", host)),
        os_name=str(data.get("os_name", "Windows")),
        uptime_str=_format_uptime(float(data.get("uptime_sec", 0))),
        server_time=str(data.get("server_time") or ""),
        cpu_name=str(data.get("cpu_name", "CPU")).strip(),
        cpu_cores=int(data.get("cpu_cores", 0)),
        cpu_logical=int(data.get("cpu_logical", 0)),
        cpu_percent=float(data.get("cpu_percent", 0.0)),
        ram_total_gb=ram_total_gb,
        ram_used_gb=ram_used_gb,
        ram_free_gb=ram_free_gb,
        ram_percent=ram_percent,
        net_rx_kbps=round(float(data.get("net_rx_bps", 0.0)) / 1024.0, 2),
        net_tx_kbps=round(float(data.get("net_tx_bps", 0.0)) / 1024.0, 2),
        disks=disks,
    )


def collect_wmi_metrics(conn: ServerConnection) -> SystemMetrics:
    """Collects remote Windows CPU/RAM/Disk/Net via hardened WMI (Windows host only)."""
    import pythoncom
    import win32com.client

    def _com_op():
        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        svc = None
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
                break
            except Exception as exc:
                last_exc = exc
                svc = None
    
        if svc is None:
            raise last_exc or RuntimeError("WMI ConnectServer falló")
    
        cpu_loads: list[float] = []
        cpu_name = ""
        cores = 0
        logical = 0
        for proc in svc.ExecQuery(
            "SELECT Name, LoadPercentage, NumberOfCores, NumberOfLogicalProcessors FROM Win32_Processor"
        ):
            if not cpu_name and proc.Name:
                cpu_name = str(proc.Name).strip()
            if proc.LoadPercentage is not None:
                cpu_loads.append(float(proc.LoadPercentage))
            cores += int(proc.NumberOfCores or 0)
            logical += int(proc.NumberOfLogicalProcessors or 0)
    
        cpu_percent = round(sum(cpu_loads) / len(cpu_loads), 1) if cpu_loads else 0.0
    
        hostname = conn.host
        os_name = "Windows Server"
        uptime_str = "N/D"
        server_time = ""
        ram_total_gb = 0.0
        ram_free_gb = 0.0
        ram_used_gb = 0.0
        ram_percent = 0.0
    
        for os_obj in svc.ExecQuery(
            "SELECT CSName, Caption, LastBootUpTime, LocalDateTime, TotalVisibleMemorySize, FreePhysicalMemory "
            "FROM Win32_OperatingSystem"
        ):
            hostname = str(os_obj.CSName or conn.host).strip()
            os_name = str(os_obj.Caption or "Windows").strip()
            raw_local_dt = str(getattr(os_obj, "LocalDateTime", "") or "")
            server_time = _parse_wmi_clock(raw_local_dt) or datetime.now().strftime("%H:%M:%S")
            uptime_str = _parse_wmi_datetime(str(os_obj.LastBootUpTime or ""), raw_local_dt)
            total_kb = float(os_obj.TotalVisibleMemorySize or 0)
            free_kb = float(os_obj.FreePhysicalMemory or 0)
            used_kb = max(0.0, total_kb - free_kb)
            ram_total_gb = round(total_kb / (1024**2), 2)
            ram_free_gb = round(free_kb / (1024**2), 2)
            ram_used_gb = round(used_kb / (1024**2), 2)
            ram_percent = round((used_kb / total_kb) * 100.0, 1) if total_kb > 0 else 0.0
            break
    
        disks: list[DiskMetric] = []
        for d in svc.ExecQuery(
            "SELECT DeviceID, VolumeName, Size, FreeSpace FROM Win32_LogicalDisk WHERE DriveType = 3"
        ):
            total_b = float(d.Size or 0)
            free_b = float(d.FreeSpace or 0)
            if total_b <= 0:
                continue
            used_b = max(0.0, total_b - free_b)
            disks.append(
                DiskMetric(
                    device=str(d.DeviceID),
                    label=str(d.VolumeName or "Local"),
                    total_gb=round(total_b / (1024**3), 2),
                    used_gb=round(used_b / (1024**3), 2),
                    free_gb=round(free_b / (1024**3), 2),
                    percent=round((used_b / total_b) * 100.0, 1),
                )
            )
    
        net_rx_bps = 0.0
        net_tx_bps = 0.0
        try:
            for nic in svc.ExecQuery(
                "SELECT BytesReceivedPersec, BytesSentPersec "
                "FROM Win32_PerfFormattedData_Tcpip_NetworkInterface"
            ):
                net_rx_bps += float(nic.BytesReceivedPersec or 0)
                net_tx_bps += float(nic.BytesSentPersec or 0)
        except Exception:
            pass
    
        return SystemMetrics(
            host=conn.host,
            source="WMI / DCOM",
            hostname=hostname,
            os_name=os_name,
            uptime_str=uptime_str,
            server_time=server_time,
            cpu_name=cpu_name or "CPU",
            cpu_cores=cores,
            cpu_logical=logical,
            cpu_percent=cpu_percent,
            ram_total_gb=ram_total_gb,
            ram_used_gb=ram_used_gb,
            ram_free_gb=ram_free_gb,
            ram_percent=ram_percent,
            net_rx_kbps=round(net_rx_bps / 1024.0, 2),
            net_tx_kbps=round(net_tx_bps / 1024.0, 2),
            disks=disks,
        )
    pythoncom.CoInitialize()
    try:
        return _com_op()
    finally:
        pythoncom.CoUninitialize()


# Multi-transport PowerShell CIM probe (Windows host)
_CIM_MULTI_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$target = $env:CRDP_HOST
$user = $env:CRDP_USER
$pass = $env:CRDP_PASS
$mode = $env:CRDP_MODE

$cred = $null
if ($user -and $pass) {
    $sec = ConvertTo-SecureString $pass -AsPlainText -Force
    $cred = New-Object System.Management.Automation.PSCredential($user, $sec)
}

$session = $null
$usedProto = ''
$errs = @()

$attempts = @()
if ($mode -ne 'winrm') {
    $attempts += @{ Name = 'CIM / DCOM'; Opt = (New-CimSessionOption -Protocol Dcom) }
}
$attempts += @{ Name = 'WinRM HTTP'; Opt = (New-CimSessionOption -Protocol Wsman) }
$attempts += @{ Name = 'WinRM HTTPS'; Opt = (New-CimSessionOption -Protocol Wsman -UseSsl -SkipCACheck -SkipCNCheck -SkipRevocationCheck) }

foreach ($a in $attempts) {
    try {
        $p = @{ ComputerName = $target; SessionOption = $a.Opt; OperationTimeoutSec = 8 }
        if ($cred) { $p['Credential'] = $cred }
        $session = New-CimSession @p
        $usedProto = $a.Name
        break
    } catch {
        $errs += ($a.Name + ': ' + $_.Exception.Message)
    }
}

if ($null -eq $session) {
    [Console]::Error.WriteLine(($errs -join ' || '))
    exit 1
}

try {
    $cpus = @(Get-CimInstance -CimSession $session -ClassName Win32_Processor)
    $os = Get-CimInstance -CimSession $session -ClassName Win32_OperatingSystem
    $disks = @(Get-CimInstance -CimSession $session -ClassName Win32_LogicalDisk -Filter "DriveType=3")
    $netRx = 0; $netTx = 0
    try {
        $nics = @(Get-CimInstance -CimSession $session -ClassName Win32_PerfFormattedData_Tcpip_NetworkInterface)
        $netRx = ($nics | Measure-Object -Property BytesReceivedPersec -Sum).Sum
        $netTx = ($nics | Measure-Object -Property BytesSentPersec -Sum).Sum
        if ($null -eq $netRx) { $netRx = 0 }
        if ($null -eq $netTx) { $netTx = 0 }
    } catch {}

    $cpuLoad = ($cpus | Measure-Object -Property LoadPercentage -Average).Average
    if ($null -eq $cpuLoad) { $cpuLoad = 0 }
    $cores = ($cpus | Measure-Object -Property NumberOfCores -Sum).Sum
    $logical = ($cpus | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum
    $srvNow = if ($os.LocalDateTime) { [datetime]$os.LocalDateTime } else { Get-Date }
    $uptimeSec = if ($os.LastBootUpTime) { ($srvNow - [datetime]$os.LastBootUpTime).TotalSeconds } else { 0 }

    $out = [PSCustomObject]@{
        proto = $usedProto
        hostname = $os.CSName
        os_name = $os.Caption
        uptime_sec = [math]::Max(0, [int]$uptimeSec)
        server_time = $srvNow.ToString('HH:mm:ss')
        cpu_name = if ($cpus.Count -gt 0) { $cpus[0].Name } else { 'CPU' }
        cpu_cores = [int]$cores
        cpu_logical = [int]$logical
        cpu_percent = [math]::Round([double]$cpuLoad, 1)
        ram_total_kb = [double]$os.TotalVisibleMemorySize
        ram_free_kb = [double]$os.FreePhysicalMemory
        net_rx_bps = [double]$netRx
        net_tx_bps = [double]$netTx
        disks = @($disks | ForEach-Object {
            [PSCustomObject]@{
                device = $_.DeviceID
                label = if ($_.VolumeName) { $_.VolumeName } else { 'Local' }
                size = [double]$_.Size
                free = [double]$_.FreeSpace
            }
        })
    }
    $out | ConvertTo-Json -Depth 4 -Compress
} finally {
    Remove-CimSession -CimSession $session -ErrorAction SilentlyContinue
}
"""

# Executed remotely on a target Windows Server over WinRM (used from Linux/macOS via pywinrm)
_REMOTE_WINRM_PS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$cpus = @(Get-CimInstance Win32_Processor)
if ($cpus.Count -eq 0) { $cpus = @(Get-WmiObject Win32_Processor) }
$os = Get-CimInstance Win32_OperatingSystem
if (-not $os) { $os = Get-WmiObject Win32_OperatingSystem }
$disks = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3")
if ($disks.Count -eq 0) { $disks = @(Get-WmiObject Win32_LogicalDisk -Filter "DriveType=3") }
$netRx = 0; $netTx = 0
$nics = @(Get-CimInstance Win32_PerfFormattedData_Tcpip_NetworkInterface)
if ($nics.Count -gt 0) {
    $netRx = ($nics | Measure-Object -Property BytesReceivedPersec -Sum).Sum
    $netTx = ($nics | Measure-Object -Property BytesSentPersec -Sum).Sum
}
if ($null -eq $netRx) { $netRx = 0 }
if ($null -eq $netTx) { $netTx = 0 }
$cpuLoad = ($cpus | Measure-Object -Property LoadPercentage -Average).Average
if ($null -eq $cpuLoad) { $cpuLoad = 0 }
$cores = ($cpus | Measure-Object -Property NumberOfCores -Sum).Sum
$logical = ($cpus | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum
$boot = $os.LastBootUpTime
if ($boot -is [string]) { $boot = [System.Management.ManagementDateTimeConverter]::ToDateTime($boot) }
$srvNow = $os.LocalDateTime
if ($srvNow -is [string]) { $srvNow = [System.Management.ManagementDateTimeConverter]::ToDateTime($srvNow) }
if (-not $srvNow) { $srvNow = Get-Date }
$uptimeSec = if ($boot) { ($srvNow - $boot).TotalSeconds } else { 0 }
$out = [PSCustomObject]@{
    hostname = $os.CSName
    os_name = $os.Caption
    uptime_sec = [math]::Max(0, [int]$uptimeSec)
    server_time = $srvNow.ToString('HH:mm:ss')
    cpu_name = if ($cpus.Count -gt 0) { $cpus[0].Name } else { 'CPU' }
    cpu_cores = [int]$cores
    cpu_logical = [int]$logical
    cpu_percent = [math]::Round([double]$cpuLoad, 1)
    ram_total_kb = [double]$os.TotalVisibleMemorySize
    ram_free_kb = [double]$os.FreePhysicalMemory
    net_rx_bps = [double]$netRx
    net_tx_bps = [double]$netTx
    disks = @($disks | ForEach-Object {
        [PSCustomObject]@{
            device = $_.DeviceID
            label = if ($_.VolumeName) { $_.VolumeName } else { 'Local' }
            size = [double]$_.Size
            free = [double]$_.FreeSpace
        }
    })
}
$out | ConvertTo-Json -Depth 4 -Compress
"""


def collect_winrm_metrics(conn: ServerConnection, mode: str = "auto") -> SystemMetrics:
    """Collects remote Windows metrics via PowerShell CIM (Windows) or pywinrm (Linux/macOS)."""
    if not _IS_WINDOWS:
        return collect_pywinrm_metrics(conn)

    env = os.environ.copy()
    env["CRDP_HOST"] = conn.host
    env["CRDP_USER"] = conn.full_username
    env["CRDP_PASS"] = conn.password
    env["CRDP_MODE"] = mode

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _CIM_MULTI_PS_SCRIPT],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        env=env,
        creationflags=creation_flags,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Error CIM/WinRM").strip()
        raise RuntimeError(err)

    data = json.loads(proc.stdout.strip())
    return _metrics_from_json_payload(conn.host, data, "WinRM / CIM")


def collect_pywinrm_metrics(conn: ServerConnection) -> SystemMetrics:
    """Pure-Python WinRM collector for Linux and macOS targeting remote Windows servers."""
    try:
        import winrm  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Falta el paquete 'pywinrm' para monitoreo remoto WinRM desde Linux/macOS "
            "(instalá con: pip install pywinrm)."
        ) from exc

    user = (conn.full_username or "").strip()
    pwd = conn.password or ""
    if not user or not pwd:
        raise RuntimeError("Se requieren usuario y clave para consultar WinRM desde Linux/macOS.")

    attempts = [
        (f"http://{conn.host}:5985/wsman", "ntlm", "WinRM HTTP (NTLM)"),
        (f"https://{conn.host}:5986/wsman", "ntlm", "WinRM HTTPS (NTLM)"),
        (f"http://{conn.host}:5985/wsman", "basic", "WinRM HTTP (Basic)"),
        (f"https://{conn.host}:5986/wsman", "basic", "WinRM HTTPS (Basic)"),
    ]

    errs: list[str] = []
    for endpoint, transport, label in attempts:
        try:
            sess = winrm.Session(
                endpoint,
                auth=(user, pwd),
                transport=transport,
                server_cert_validation="ignore",
                operation_timeout_sec=8,
                read_timeout_sec=14,
            )
            res = sess.run_ps(_REMOTE_WINRM_PS_SCRIPT)
            if res.status_code == 0 and res.std_out:
                text = res.std_out.decode("utf-8", errors="replace").strip()
                # Take last JSON line in case PowerShell printed warnings
                json_line = next((ln for ln in reversed(text.splitlines()) if ln.strip().startswith("{")), text)
                data = json.loads(json_line)
                data["proto"] = label
                return _metrics_from_json_payload(conn.host, data, label)
            err_txt = (res.std_err or res.std_out or b"").decode("utf-8", errors="replace").strip()
            errs.append(f"{label}: {err_txt[:140]}")
        except Exception as exc:
            errs.append(f"{label}: {str(exc)[:140]}")

    raise RuntimeError(" || ".join(errs))


def fetch_server_metrics(conn: ServerConnection, scope: str = "default") -> SystemMetrics:
    """Unified cross-platform entry point for local and remote server monitoring."""
    if _is_local_host(conn.host):
        return collect_local_metrics(conn.host, scope=scope)

    method = (conn.monitor_method or "auto").lower()
    errors: list[str] = []

    if _IS_WINDOWS and method in ("auto", "wmi"):
        try:
            return collect_wmi_metrics(conn)
        except Exception as exc:
            errors.append(f"WMI: {exc}")
            if method == "wmi":
                return SystemMetrics(
                    host=conn.host,
                    source="WMI",
                    error=_format_monitor_error(conn, errors),
                )

    if method in ("auto", "winrm", "wmi"):
        try:
            return collect_winrm_metrics(conn, mode=method)
        except Exception as exc:
            errors.append(f"WinRM: {exc}")

    return SystemMetrics(
        host=conn.host,
        source="Sin conexión",
        error=_format_monitor_error(conn, errors),
    )


def _format_monitor_error(conn: ServerConnection, errors: list[str]) -> str:
    raw = " | ".join(e.splitlines()[0][:180] for e in errors)
    raw_low = raw.lower()
    hints: list[str] = []

    if conn.username and not conn.password:
        hints.append(
            "La clave no está guardada en este equipo. Editá la conexión y volvé a ingresar la clave."
        )
    if not _IS_WINDOWS:
        hints.append(
            "Desde Linux/macOS el monitoreo remoto de servidores Windows usa WinRM (puertos 5985 HTTP o 5986 HTTPS)."
        )
        hints.append(
            "En el servidor Windows destino ejecutá una vez en PowerShell como Administrador:\n"
            "  Enable-PSRemoting -Force\n"
            "  Set-Item WSMan:\\localhost\\Service\\Auth\\Basic -Value $true"
        )
    else:
        if "trustedhosts" in raw_low or "kerberos" in raw_low:
            hints.append(
                "Esta PC no está en el dominio del servidor para WinRM. Ejecutá una vez como Administrador "
                "en PowerShell de ESTA PC:\n"
                "  Set-Item WSMan:\\localhost\\Client\\TrustedHosts -Value \"*\" -Force"
            )
        if "0x80070005" in raw_low or "acceso denegado" in raw_low or "access is denied" in raw_low:
            hints.append(
                "Acceso denegado: usá formato DOMINIO\\usuario con permisos de Administrador en el servidor."
            )
        if not hints:
            hints.append(
                "Verificá credenciales de Administrador y que WMI (puerto 135) o WinRM (5985) estén accesibles "
                "desde esta PC. En el servidor destino: Enable-PSRemoting -Force"
            )

    return (
        f"No se pudieron obtener métricas remotas de {conn.host}.\n"
        f"Detalle: {raw}\n\n"
        + "\n".join(f"• {h}" for h in hints)
    )


class MonitorWorker(QThread):
    """Periodically polls CPU, RAM, Disk, and Network metrics for a server."""

    metrics_ready = Signal(object)  # SystemMetrics

    def __init__(
        self,
        conn: ServerConnection,
        interval_ms: int = 2000,
        single_shot: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.conn = conn
        self.interval_ms = max(1000, interval_ms)
        self.single_shot = single_shot
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        while not self._stop_flag:
            metrics = fetch_server_metrics(self.conn, scope="single")
            if self._stop_flag:
                break
            self.metrics_ready.emit(metrics)
            if self.single_shot:
                break
            slept = 0
            while slept < self.interval_ms and not self._stop_flag:
                step = min(150, self.interval_ms - slept)
                self.msleep(step)
                slept += step


@dataclass
class ProcessInfo:
    """Snapshot of a running local or remote OS process."""

    pid: int
    name: str
    cpu_pct: float
    ram_mb: float
    user: str = ""


_PROCESSES_CIM_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$target = $env:CRDP_HOST
$user = $env:CRDP_USER
$pass = $env:CRDP_PASS
$limit = 100
if ($env:CRDP_LIMIT) { [void][int]::TryParse($env:CRDP_LIMIT, [ref]$limit) }

$cred = $null
if ($user -and $pass) {
    $sec = ConvertTo-SecureString $pass -AsPlainText -Force
    $cred = New-Object System.Management.Automation.PSCredential($user, $sec)
}

$session = $null
$usedProto = ''
$errs = @()
$attempts = @(
    @{ Name = 'CIM / DCOM'; Opt = (New-CimSessionOption -Protocol Dcom) },
    @{ Name = 'WinRM HTTP'; Opt = (New-CimSessionOption -Protocol Wsman) },
    @{ Name = 'WinRM HTTPS'; Opt = (New-CimSessionOption -Protocol Wsman -UseSsl -SkipCACheck -SkipCNCheck -SkipRevocationCheck) }
)

foreach ($a in $attempts) {
    try {
        $p = @{ ComputerName = $target; SessionOption = $a.Opt; OperationTimeoutSec = 10 }
        if ($cred) { $p['Credential'] = $cred }
        $session = New-CimSession @p
        $usedProto = $a.Name
        break
    } catch {
        $errs += ($a.Name + ': ' + $_.Exception.Message)
    }
}

if ($null -eq $session) {
    [Console]::Error.WriteLine(($errs -join ' || '))
    exit 1
}

try {
    $cs = Get-CimInstance -CimSession $session -ClassName Win32_ComputerSystem -ErrorAction SilentlyContinue
    $logical = if ($cs -and $cs.NumberOfLogicalProcessors) { [int]$cs.NumberOfLogicalProcessors } else { 1 }
    if ($logical -lt 1) { $logical = 1 }

    $procs = @(Get-CimInstance -CimSession $session -ClassName Win32_PerfFormattedData_PerfProc_Process -Filter "Name <> '_Total' AND Name <> 'Idle'" -ErrorAction Stop)
    $rows = @($procs | Where-Object { $_.IDProcess -gt 0 } | ForEach-Object {
        $cpu = [math]::Round([math]::Min(100.0, ([double]$_.PercentProcessorTime) / $logical), 1)
        $ram = [math]::Round(([double]$_.WorkingSetPrivate) / 1048576.0, 1)
        [PSCustomObject]@{
            pid = [int]$_.IDProcess
            name = [string]$_.Name
            cpu_pct = $cpu
            ram_mb = $ram
            user = ''
        }
    } | Sort-Object -Property @{Expression='cpu_pct';Descending=$true}, @{Expression='ram_mb';Descending=$true} | Select-Object -First $limit)

    [PSCustomObject]@{
        proto = $usedProto
        processes = $rows
    } | ConvertTo-Json -Depth 4 -Compress
} finally {
    Remove-CimSession -CimSession $session -ErrorAction SilentlyContinue
}
"""


_REMOTE_WINRM_PROCS_PS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$cs = Get-CimInstance Win32_ComputerSystem
if (-not $cs) { $cs = Get-WmiObject Win32_ComputerSystem }
$logical = if ($cs -and $cs.NumberOfLogicalProcessors) { [int]$cs.NumberOfLogicalProcessors } else { 1 }
if ($logical -lt 1) { $logical = 1 }
$procs = @(Get-CimInstance Win32_PerfFormattedData_PerfProc_Process -Filter "Name <> '_Total' AND Name <> 'Idle'")
if ($procs.Count -eq 0) {
    $procs = @(Get-Process | ForEach-Object {
        [PSCustomObject]@{ IDProcess = $_.Id; Name = $_.ProcessName; PercentProcessorTime = 0; WorkingSetPrivate = $_.WorkingSet64 }
    })
}
$rows = @($procs | Where-Object { $_.IDProcess -gt 0 } | ForEach-Object {
    [PSCustomObject]@{
        pid = [int]$_.IDProcess
        name = [string]$_.Name
        cpu_pct = [math]::Round([math]::Min(100.0, ([double]$_.PercentProcessorTime) / $logical), 1)
        ram_mb = [math]::Round(([double]$_.WorkingSetPrivate) / 1048576.0, 1)
        user = ''
    }
} | Sort-Object -Property @{Expression='cpu_pct';Descending=$true}, @{Expression='ram_mb';Descending=$true} | Select-Object -First 100)
[PSCustomObject]@{ processes = $rows } | ConvertTo-Json -Depth 4 -Compress
"""


def _collect_local_processes(limit: int = 100, stop_check=None) -> tuple[list[ProcessInfo], str]:
    logical = max(1, psutil.cpu_count(logical=True) or 1)
    procs = []
    for p in psutil.process_iter(["pid", "name", "memory_info", "username"]):
        if stop_check and stop_check():
            return ([], "Cancelado")
        try:
            pid = int(p.info.get("pid") or 0)
            if pid <= 0:
                continue
            p.cpu_percent(None)
            procs.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    # Short non-blocking sampling interval split into 50ms slices for instant cancellation
    slept = 0.0
    while slept < 0.15:
        if stop_check and stop_check():
            return ([], "Cancelado")
        time.sleep(0.05)
        slept += 0.05

    items: list[ProcessInfo] = []
    for p in procs:
        if stop_check and stop_check():
            return ([], "Cancelado")
        try:
            pid = int(p.pid)
            info = p.info
            name = str(info.get("name") or "").strip() or f"PID {pid}"
            raw_cpu = float(p.cpu_percent(None) or 0.0)
            cpu_pct = round(min(100.0, raw_cpu / logical), 1)
            mi = info.get("memory_info")
            ram_mb = round((float(mi.rss) if mi else 0.0) / (1024.0 * 1024.0), 1)
            user = str(info.get("username") or "").strip()
            items.append(ProcessInfo(pid=pid, name=name, cpu_pct=cpu_pct, ram_mb=ram_mb, user=user))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    items.sort(key=lambda x: (x.cpu_pct, x.ram_mb), reverse=True)
    return (items[: max(1, limit)], "Local (psutil)")


def _collect_wmi_processes(conn: ServerConnection, limit: int = 100) -> tuple[list[ProcessInfo], str]:
    import pythoncom
    import win32com.client

    def _com_op():
        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        svc = None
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
                break
            except Exception as exc:
                last_exc = exc
                svc = None
    
        if svc is None:
            raise last_exc or RuntimeError("WMI ConnectServer falló")
    
        logical = 1
        try:
            for cs in svc.ExecQuery("SELECT NumberOfLogicalProcessors FROM Win32_ComputerSystem"):
                logical = max(1, int(cs.NumberOfLogicalProcessors or 1))
                break
        except Exception:
            logical = 1
    
        items: list[ProcessInfo] = []
        for obj in svc.ExecQuery(
            "SELECT IDProcess, Name, PercentProcessorTime, WorkingSetPrivate "
            "FROM Win32_PerfFormattedData_PerfProc_Process "
            "WHERE Name <> '_Total' AND Name <> 'Idle'"
        ):
            pid = int(getattr(obj, "IDProcess", 0) or 0)
            if pid <= 0:
                continue
            raw_name = str(getattr(obj, "Name", "") or "").strip() or f"PID {pid}"
            raw_cpu = float(getattr(obj, "PercentProcessorTime", 0) or 0.0)
            cpu_pct = round(min(100.0, raw_cpu / logical), 1)
            ws_bytes = float(getattr(obj, "WorkingSetPrivate", 0) or 0.0)
            ram_mb = round(ws_bytes / (1024.0 * 1024.0), 1)
            items.append(ProcessInfo(pid=pid, name=raw_name, cpu_pct=cpu_pct, ram_mb=ram_mb, user=""))
    
        items.sort(key=lambda x: (x.cpu_pct, x.ram_mb), reverse=True)
        return (items[: max(1, limit)], "WMI / DCOM")
    pythoncom.CoInitialize()
    try:
        return _com_op()
    finally:
        pythoncom.CoUninitialize()


def _parse_processes_payload(data: dict, default_source: str, limit: int = 100) -> tuple[list[ProcessInfo], str]:
    raw_rows = data.get("processes") or []
    if isinstance(raw_rows, dict):
        raw_rows = [raw_rows]
    items: list[ProcessInfo] = []
    for r in raw_rows:
        try:
            pid = int(r.get("pid") or 0)
            if pid <= 0:
                continue
            items.append(
                ProcessInfo(
                    pid=pid,
                    name=str(r.get("name") or f"PID {pid}").strip(),
                    cpu_pct=round(float(r.get("cpu_pct") or 0.0), 1),
                    ram_mb=round(float(r.get("ram_mb") or 0.0), 1),
                    user=str(r.get("user") or "").strip(),
                )
            )
        except Exception:
            continue
    items.sort(key=lambda x: (x.cpu_pct, x.ram_mb), reverse=True)
    return (items[: max(1, limit)], str(data.get("proto") or default_source))


def _collect_winrm_processes(conn: ServerConnection, limit: int = 100) -> tuple[list[ProcessInfo], str]:
    if not _IS_WINDOWS:
        import winrm  # type: ignore

        user = (conn.full_username or "").strip()
        pwd = conn.password or ""
        if not user or not pwd:
            raise RuntimeError("Se requieren credenciales para listar procesos vía WinRM.")
        last_err = ""
        for endpoint, transport, label in (
            (f"http://{conn.host}:5985/wsman", "ntlm", "WinRM HTTP (NTLM)"),
            (f"https://{conn.host}:5986/wsman", "ntlm", "WinRM HTTPS (NTLM)"),
            (f"http://{conn.host}:5985/wsman", "basic", "WinRM HTTP (Basic)"),
        ):
            try:
                sess = winrm.Session(
                    endpoint,
                    auth=(user, pwd),
                    transport=transport,
                    server_cert_validation="ignore",
                    operation_timeout_sec=10,
                    read_timeout_sec=16,
                )
                res = sess.run_ps(_REMOTE_WINRM_PROCS_PS_SCRIPT)
                if res.status_code == 0 and res.std_out:
                    text = res.std_out.decode("utf-8", errors="replace").strip()
                    jline = next((ln for ln in reversed(text.splitlines()) if ln.strip().startswith("{")), text)
                    return _parse_processes_payload(json.loads(jline), label, limit=limit)
                last_err = (res.std_err or res.std_out or b"").decode("utf-8", errors="replace").strip()[:160]
            except Exception as exc:
                last_err = str(exc)[:160]
        raise RuntimeError(last_err or "No se pudo consultar procesos por WinRM.")

    env = os.environ.copy()
    env["CRDP_HOST"] = conn.host
    env["CRDP_USER"] = conn.full_username
    env["CRDP_PASS"] = conn.password
    env["CRDP_LIMIT"] = str(max(1, limit))

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PROCESSES_CIM_PS_SCRIPT],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=22,
        env=env,
        creationflags=creation_flags,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Error CIM/WinRM procesos").strip()
        raise RuntimeError(err)

    return _parse_processes_payload(json.loads(proc.stdout.strip()), "WinRM / CIM", limit=limit)


def fetch_top_processes(
    conn: ServerConnection,
    limit: int = 100,
    stop_check=None,
) -> tuple[list[ProcessInfo], str]:
    """Returns (top_processes, source_label) for local PC or remote Windows Server (2012-2025)."""
    if _is_local_host(conn.host):
        return _collect_local_processes(limit=limit, stop_check=stop_check)

    errors: list[str] = []
    if _IS_WINDOWS:
        try:
            return _collect_wmi_processes(conn, limit=limit)
        except Exception as exc:
            errors.append(f"WMI: {exc}")

    try:
        return _collect_winrm_processes(conn, limit=limit)
    except Exception as exc:
        errors.append(f"WinRM: {exc}")

    raise RuntimeError(" | ".join(e.splitlines()[0][:180] for e in errors))


class ProcessListWorker(QThread):
    """Fetches running processes for the monitored host without blocking the UI thread."""

    processes_ready = Signal(list, str)  # list[ProcessInfo], source_label
    processes_error = Signal(str)

    def __init__(self, conn: ServerConnection, limit: int = 100, parent=None) -> None:
        super().__init__(parent)
        self.conn = conn
        self.limit = limit
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        try:
            items, source = fetch_top_processes(
                self.conn,
                limit=self.limit,
                stop_check=lambda: self._stop_flag,
            )
            if self._stop_flag:
                return
            self.processes_ready.emit(items, source)
        except Exception as exc:
            if not self._stop_flag:
                self.processes_error.emit(str(exc))


class BatchMonitorWorker(QThread):
    """Fetches CPU, RAM, Disk, and Network metrics for multiple pinned servers in parallel."""

    server_metrics_ready = Signal(str, object)  # server_id, SystemMetrics

    def __init__(self, servers: list[ServerConnection], parent=None) -> None:
        super().__init__(parent)
        self.servers = list(servers)
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        if not self.servers:
            return
        pool = ThreadPoolExecutor(max_workers=min(8, max(1, len(self.servers))))
        try:
            futs = {pool.submit(fetch_server_metrics, srv, "board"): srv.id for srv in self.servers}
            for fut in as_completed(futs):
                if self._stop_flag:
                    break
                sid = futs[fut]
                try:
                    m = fut.result()
                except Exception as exc:
                    m = SystemMetrics(host=sid, source="Error", error=str(exc))
                if not self._stop_flag:
                    self.server_metrics_ready.emit(sid, m)
        finally:
            pool.shutdown(wait=not self._stop_flag, cancel_futures=True)
