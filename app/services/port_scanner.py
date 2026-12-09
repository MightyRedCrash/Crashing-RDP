"""High-speed concurrent TCP port scanner reporting both open and closed ports."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import socket
import time

from PySide6.QtCore import QThread, Signal

from app.core.models import PortScanItem

CRASHING_MONITOR_PORTS: dict[int, str] = {
    135: "Monitor Crashing-RDP (WMI/RPC)",
    5985: "Monitor Crashing-RDP (WinRM HTTP)",
    5986: "Monitor Crashing-RDP (WinRM HTTPS)",
}


COMMON_SERVICES: dict[int, str] = {
    20: "FTP-Data",
    21: "FTP",
    22: "SSH",
    23: "Telnet",
    25: "SMTP",
    53: "DNS",
    67: "DHCP",
    80: "HTTP",
    88: "Kerberos",
    110: "POP3",
    123: "NTP",
    135: "MS-RPC",
    137: "NetBIOS-NS",
    138: "NetBIOS-DGM",
    139: "NetBIOS-SSN",
    143: "IMAP",
    161: "SNMP",
    389: "LDAP",
    443: "HTTPS",
    445: "SMB / CIFS",
    465: "SMTPS",
    587: "SMTP-Sub",
    636: "LDAPS",
    993: "IMAPS",
    995: "POP3S",
    1433: "MS SQL Server",
    1434: "MS SQL Browser",
    1521: "Oracle DB",
    1723: "PPTP",
    2049: "NFS",
    2375: "Docker",
    2376: "Docker TLS",
    3000: "Dev Web / Grafana",
    3306: "MySQL / MariaDB",
    3389: "RDP",
    4443: "HTTPS Alt",
    5000: "HTTP Alt / Flask",
    5432: "PostgreSQL",
    5672: "RabbitMQ",
    5900: "VNC",
    5985: "WinRM HTTP",
    5986: "WinRM HTTPS",
    6379: "Redis",
    6443: "Kubernetes API",
    8000: "HTTP Alt",
    8080: "HTTP Proxy / Alt",
    8443: "HTTPS Alt",
    8888: "HTTP Alt",
    9000: "Portainer / Sonar",
    9090: "Prometheus",
    9200: "Elasticsearch",
    27017: "MongoDB",
}

PORT_PRESETS: dict[str, list[int]] = {
    "Windows & RDP": [21, 22, 53, 80, 88, 135, 139, 389, 443, 445, 636, 1433, 3389, 5985, 5986, 8080],
    "Top 35 Comunes": [
        21, 22, 23, 25, 53, 80, 88, 110, 135, 139, 143, 389, 443, 445,
        587, 636, 993, 1433, 1521, 2375, 3000, 3306, 3389, 5000, 5432,
        5900, 5985, 5986, 6379, 8000, 8080, 8443, 9090, 9200, 27017,
    ],
    "Web & APIs": [80, 443, 3000, 4443, 5000, 8000, 8080, 8443, 8888, 9000, 9090],
    "Bases de Datos": [1433, 1434, 1521, 3306, 5432, 6379, 9200, 27017],
}


def parse_ports_expression(expr: str) -> list[int]:
    """Parses strings like '22, 80, 443, 3389, 8000-8010' into sorted unique ports."""
    ports: set[int] = set()
    for token in expr.replace(";", ",").split(","):
        part = token.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            try:
                start = max(1, min(65535, int(bounds[0].strip())))
                end = max(1, min(65535, int(bounds[1].strip())))
                if start > end:
                    start, end = end, start
                for p in range(start, min(end + 1, start + 2001)):
                    ports.add(p)
            except ValueError:
                continue
        else:
            try:
                p = int(part)
                if 1 <= p <= 65535:
                    ports.add(p)
            except ValueError:
                continue
    return sorted(ports)


def service_name_for_port(port: int) -> str:
    if port in COMMON_SERVICES:
        return COMMON_SERVICES[port]
    try:
        return socket.getservbyport(port, "tcp").upper()
    except OSError:
        return "Desconocido"


def scan_single_port(ip: str, port: int, timeout_sec: float = 0.65) -> PortScanItem:
    t0 = time.perf_counter()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_sec)
    try:
        res = sock.connect_ex((ip, port))
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        is_open = res == 0
        banner = ""
        if is_open:
            try:
                sock.settimeout(0.25)
                raw = sock.recv(96)
                if raw:
                    banner = raw.decode("utf-8", errors="ignore").strip().splitlines()[0][:64]
            except Exception:
                pass
        return PortScanItem(
            port=port,
            service=service_name_for_port(port),
            is_open=is_open,
            latency_ms=elapsed,
            banner=banner,
        )
    except OSError:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        return PortScanItem(
            port=port,
            service=service_name_for_port(port),
            is_open=False,
            latency_ms=elapsed,
        )
    finally:
        try:
            sock.close()
        except OSError:
            pass


class PortScanWorker(QThread):
    """Threaded port scanner emitting each scanned port and overall progress."""

    port_scanned = Signal(object)  # PortScanItem
    progress_changed = Signal(int, int)  # done, total
    scan_error = Signal(str)
    scan_finished = Signal(str, list)  # resolved_ip, list[PortScanItem]

    def __init__(
        self,
        host: str,
        ports: list[int],
        timeout_sec: float = 0.65,
        max_workers: int = 48,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.host = host.strip()
        self.ports = ports
        self.timeout_sec = timeout_sec
        self.max_workers = max_workers
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        if not self.host:
            self.scan_error.emit("Ingresá un host o IP válido para escanear.")
            return
        if not self.ports:
            self.scan_error.emit("No hay puertos válidos para escanear.")
            return

        try:
            ip = socket.gethostbyname(self.host)
        except socket.gaierror as exc:
            self.scan_error.emit(f"No se pudo resolver el host '{self.host}': {exc}")
            return

        total = len(self.ports)
        done = 0
        results: list[PortScanItem] = []

        pool = ThreadPoolExecutor(max_workers=min(self.max_workers, max(1, total)))
        try:
            futures = {
                pool.submit(scan_single_port, ip, port, self.timeout_sec): port
                for port in self.ports
            }
            for fut in as_completed(futures):
                if self._stop_flag:
                    break
                try:
                    item = fut.result()
                except Exception:
                    port = futures[fut]
                    item = PortScanItem(port=port, service=service_name_for_port(port), is_open=False)
                if self._stop_flag:
                    break
                results.append(item)
                done += 1
                self.port_scanned.emit(item)
                self.progress_changed.emit(done, total)
        finally:
            pool.shutdown(wait=not self._stop_flag, cancel_futures=True)

        if not self._stop_flag:
            results.sort(key=lambda r: r.port)
            self.scan_finished.emit(ip, results)


class MultiPortCompareWorker(QThread):
    """Concurrent multi-server port scanner (2-3 servers) for side-by-side comparison."""

    port_result = Signal(int, object)    # server_idx, PortScanItem
    progress_changed = Signal(int, int)  # done, total
    host_error = Signal(int, str)        # server_idx, message
    compare_finished = Signal()

    def __init__(
        self,
        targets: list[tuple[str, str]],
        ports: list[int],
        timeout_sec: float = 0.6,
        max_workers: int = 48,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.targets = [(lbl, h.strip()) for lbl, h in targets if h.strip()]
        self.ports = list(ports)
        self.timeout_sec = timeout_sec
        self.max_workers = max_workers
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        if len(self.targets) < 2 or not self.ports:
            self.compare_finished.emit()
            return

        resolved: list[tuple[int, str]] = []
        for idx, (_lbl, host) in enumerate(self.targets):
            if self._stop_flag:
                break
            try:
                ip = socket.gethostbyname(host)
                resolved.append((idx, ip))
            except socket.gaierror as exc:
                self.host_error.emit(idx, f"No se pudo resolver '{host}': {exc}")

        if not resolved or self._stop_flag:
            if not self._stop_flag:
                self.compare_finished.emit()
            return

        tasks = [(idx, ip, p) for idx, ip in resolved for p in self.ports]
        total = len(tasks)
        done = 0
        pool = ThreadPoolExecutor(max_workers=min(self.max_workers, max(1, total)))
        try:
            futures = {
                pool.submit(scan_single_port, ip, port, self.timeout_sec): (idx, port)
                for idx, ip, port in tasks
            }
            for fut in as_completed(futures):
                if self._stop_flag:
                    break
                srv_idx, port = futures[fut]
                try:
                    item = fut.result()
                except Exception:
                    item = PortScanItem(port=port, service=service_name_for_port(port), is_open=False)
                if self._stop_flag:
                    break
                self.port_result.emit(srv_idx, item)
                done += 1
                self.progress_changed.emit(done, total)
        finally:
            pool.shutdown(wait=not self._stop_flag, cancel_futures=True)

        if not self._stop_flag:
            self.compare_finished.emit()
