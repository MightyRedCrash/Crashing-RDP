"""Cross-platform ICMP Ping service (Windows iphlpapi.dll + Linux/macOS native ping)."""

from __future__ import annotations

import ctypes
import math
import re
import socket
import subprocess
import sys
import time
from typing import Optional

from PySide6.QtCore import QThread, Signal

from app.core.models import PingSample

_IS_WINDOWS = sys.platform == "win32"
_IS_MACOS = sys.platform == "darwin"

if _IS_WINDOWS:
    from ctypes import wintypes

    class _IP_OPTION_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("Ttl", ctypes.c_ubyte),
            ("Tos", ctypes.c_ubyte),
            ("Flags", ctypes.c_ubyte),
            ("OptionsSize", ctypes.c_ubyte),
            ("OptionsData", ctypes.c_void_p),
        ]

    class _ICMP_ECHO_REPLY(ctypes.Structure):
        _fields_ = [
            ("Address", wintypes.ULONG),
            ("Status", wintypes.ULONG),
            ("RoundTripTime", wintypes.ULONG),
            ("DataSize", wintypes.USHORT),
            ("Reserved", wintypes.USHORT),
            ("Data", ctypes.c_void_p),
            ("Options", _IP_OPTION_INFORMATION),
        ]


_ICMP_STATUS_TEXT = {
    0: "OK",
    11001: "Buffer demasiado pequeño",
    11002: "Red de destino inaccesible",
    11003: "Host de destino inaccesible",
    11004: "Protocolo inaccesible",
    11005: "Puerto inaccesible",
    11010: "Tiempo de espera agotado",
    11013: "TTL expirado en tránsito",
    11050: "Error general ICMP",
}


def _parse_ping_output(host: str, seq: int, out: str, returncode: int, elapsed_ms: float) -> PingSample:
    """Parses Windows, Linux, and macOS ping stdout into a PingSample."""
    ip_match = re.search(r"[\[\(]([0-9a-fA-F:.]+)[\]\)]", out)
    if not ip_match:
        ip_match = re.search(r"from\s+([0-9a-fA-F:.]+)\s*:", out, re.IGNORECASE)
    ip = ip_match.group(1) if ip_match else host

    if returncode == 0:
        time_match = re.search(r"(?:time|tiempo)\s*[=<]\s*(\d+(?:\.\d+)?)\s*ms", out, re.IGNORECASE)
        ttl_match = re.search(r"TTL\s*=\s*(\d+)", out, re.IGNORECASE)
        rtt = float(time_match.group(1)) if time_match else elapsed_ms
        ttl = int(ttl_match.group(1)) if ttl_match else None
        return PingSample(seq=seq, host=host, ip=ip, success=True, latency_ms=round(rtt, 2), ttl=ttl)

    out_low = out.lower()
    if "unknown host" in out_low or "cannot resolve" in out_low or "name or service not known" in out_low:
        err = "No se pudo resolver el host"
    elif "unreachable" in out_low or "inaccesible" in out_low:
        err = "Host o red inaccesible"
    else:
        err = "Sin respuesta del host"
    return PingSample(seq=seq, host=host, ip=ip, success=False, error=err)


def _ping_unix(host: str, timeout_ms: int, seq: int) -> PingSample:
    """Executes single ICMP echo via native Linux or macOS ping utility."""
    timeout_sec = max(1, int(math.ceil(timeout_ms / 1000.0)))
    if _IS_MACOS:
        # macOS BSD ping: -W is ms wait per reply, -t is total timeout seconds
        cmd = ["ping", "-c", "1", "-W", str(max(200, int(timeout_ms))), "-t", str(timeout_sec), host]
    else:
        # Linux iputils ping: -W is wait time in seconds
        cmd = ["ping", "-c", "1", "-W", str(timeout_sec), host]

    try:
        t0 = time.perf_counter()
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(3.0, timeout_sec + 1.5),
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        return _parse_ping_output(host, seq, out, proc.returncode, elapsed_ms)
    except subprocess.TimeoutExpired:
        return PingSample(seq=seq, host=host, ip="", success=False, error="Tiempo de espera agotado")
    except Exception as exc:
        return PingSample(seq=seq, host=host, ip="", success=False, error=str(exc))


def ping_once(host: str, timeout_ms: int = 1500, seq: int = 1) -> PingSample:
    """Executes a single native ICMP echo request against host."""
    clean_host = host.strip()
    if not clean_host:
        return PingSample(seq=seq, host=host, ip="", success=False, error="Host vacío")

    if not _IS_WINDOWS:
        return _ping_unix(clean_host, timeout_ms, seq)

    try:
        ip_str = socket.gethostbyname(clean_host)
    except socket.gaierror:
        return _ping_fallback_subprocess(clean_host, timeout_ms, seq)

    try:
        iphlpapi = ctypes.windll.iphlpapi
        iphlpapi.IcmpCreateFile.restype = wintypes.HANDLE
        iphlpapi.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
        iphlpapi.IcmpSendEcho.argtypes = [
            wintypes.HANDLE,
            wintypes.ULONG,
            ctypes.c_void_p,
            wintypes.WORD,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        iphlpapi.IcmpSendEcho.restype = wintypes.DWORD

        handle = iphlpapi.IcmpCreateFile()
        if handle == wintypes.HANDLE(-1).value or not handle:
            return _ping_fallback_subprocess(clean_host, timeout_ms, seq)

        try:
            packed_ip = socket.inet_aton(ip_str)
            dest_addr = int.from_bytes(packed_ip, byteorder="little")
            payload = b"CrashingRDP-ICMP-Echo-32Bytes!!"
            reply_buf_size = ctypes.sizeof(_ICMP_ECHO_REPLY) + len(payload) + 64
            reply_buf = ctypes.create_string_buffer(reply_buf_size)

            t0 = time.perf_counter()
            ret = iphlpapi.IcmpSendEcho(
                handle,
                dest_addr,
                ctypes.c_char_p(payload),
                len(payload),
                None,
                reply_buf,
                reply_buf_size,
                timeout_ms,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            if ret > 0:
                reply = _ICMP_ECHO_REPLY.from_buffer(reply_buf)
                if reply.Status == 0:
                    rtt = float(reply.RoundTripTime) if reply.RoundTripTime > 0 else round(elapsed_ms, 2)
                    return PingSample(
                        seq=seq,
                        host=clean_host,
                        ip=ip_str,
                        success=True,
                        latency_ms=round(rtt, 2),
                        ttl=int(reply.Options.Ttl),
                    )
                err = _ICMP_STATUS_TEXT.get(reply.Status, f"Código ICMP {reply.Status}")
                return PingSample(seq=seq, host=clean_host, ip=ip_str, success=False, error=err)

            err_code = ctypes.get_last_error()
            err_msg = _ICMP_STATUS_TEXT.get(err_code, "Tiempo de espera agotado")
            return PingSample(seq=seq, host=clean_host, ip=ip_str, success=False, error=err_msg)
        finally:
            iphlpapi.IcmpCloseHandle(handle)
    except Exception:
        return _ping_fallback_subprocess(clean_host, timeout_ms, seq)


def _ping_fallback_subprocess(host: str, timeout_ms: int, seq: int) -> PingSample:
    """Fallback using Windows ping.exe when IPv6 or ICMP handle fails."""
    if not _IS_WINDOWS:
        return _ping_unix(host, timeout_ms, seq)
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["ping", "-n", "1", "-w", str(timeout_ms), host],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(3.0, timeout_ms / 1000.0 + 1.5),
            creationflags=creation_flags,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        return _parse_ping_output(host, seq, out, proc.returncode, elapsed_ms)
    except Exception as exc:
        return PingSample(seq=seq, host=host, ip="", success=False, error=str(exc))


def resolve_dns_info(host: str) -> tuple[str, str]:
    """Resolves forward IP and reverse PTR hostname for host without raising.

    Returns (resolved_hostname, resolved_ip).
    """
    clean = (host or "").strip()
    if not clean:
        return ("", "")

    resolved_ip = ""
    try:
        resolved_ip = socket.gethostbyname(clean)
    except Exception:
        try:
            infos = socket.getaddrinfo(clean, None)
            if infos:
                resolved_ip = str(infos[0][4][0])
        except Exception:
            resolved_ip = ""

    resolved_name = ""
    lookup_target = resolved_ip or clean
    try:
        ptr = socket.gethostbyaddr(lookup_target)
        if ptr and ptr[0]:
            resolved_name = str(ptr[0]).strip().rstrip(".")
    except Exception:
        resolved_name = ""

    if not resolved_name:
        try:
            fqdn = socket.getfqdn(clean)
            if fqdn and fqdn.strip():
                resolved_name = fqdn.strip().rstrip(".")
        except Exception:
            resolved_name = clean

    if not resolved_name:
        resolved_name = clean

    return (resolved_name, resolved_ip)


class ContinuousPingWorker(QThread):
    """Runs continuous or counted ping loop in a background Qt thread."""

    sample_ready = Signal(object)  # PingSample
    dns_resolved = Signal(str, str)  # resolved_hostname, resolved_ip
    finished_ping = Signal()

    def __init__(
        self,
        host: str,
        interval_ms: int = 1000,
        timeout_ms: int = 1500,
        count: Optional[int] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.host = host
        self.interval_ms = max(250, interval_ms)
        self.timeout_ms = timeout_ms
        self.count = count
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        dns_name, resolved_ip = resolve_dns_info(self.host)
        if self._stop_flag:
            self.finished_ping.emit()
            return
        self.dns_resolved.emit(dns_name, resolved_ip)

        seq = 1
        while not self._stop_flag:
            sample = ping_once(self.host, timeout_ms=self.timeout_ms, seq=seq)
            if self._stop_flag:
                break
            self.sample_ready.emit(sample)
            if self.count is not None and seq >= self.count:
                break
            seq += 1
            slept = 0
            while slept < self.interval_ms and not self._stop_flag:
                step = min(100, self.interval_ms - slept)
                self.msleep(step)
                slept += step
        self.finished_ping.emit()


class BatchStatusPingWorker(QThread):
    """Pings multiple servers quickly in parallel to update dashboard status dots."""

    status_ready = Signal(str, bool, object)  # server_id, online, latency_ms

    def __init__(self, targets: list[tuple[str, str]], timeout_ms: int = 900, parent=None) -> None:
        super().__init__(parent)
        self.targets = targets
        self.timeout_ms = timeout_ms
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        if not self.targets:
            return
        pool = ThreadPoolExecutor(max_workers=min(12, max(1, len(self.targets))))
        try:
            future_map = {
                pool.submit(ping_once, host, self.timeout_ms, 1): sid
                for sid, host in self.targets
            }
            for fut in as_completed(future_map):
                if self._stop_flag:
                    break
                sid = future_map[fut]
                try:
                    sample = fut.result()
                    if not self._stop_flag:
                        self.status_ready.emit(sid, sample.success, sample.latency_ms)
                except Exception:
                    if not self._stop_flag:
                        self.status_ready.emit(sid, False, None)
        finally:
            pool.shutdown(wait=not self._stop_flag, cancel_futures=True)
