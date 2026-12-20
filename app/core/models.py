"""Domain models for Crashing-RDP."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional
import uuid


@dataclass
class ServerConnection:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str = ""
    protocol: str = "rdp"  # "rdp" or "vnc"
    host: str = ""
    port: int = 3389
    username: str = ""
    password: str = ""
    domain: str = ""
    remember_credentials: bool = True
    is_favorite: bool = False
    is_pinned_monitor: bool = False
    group: str = "General"
    notes: str = ""
    smart_sizing: bool = True
    color_depth: int = 32
    redirect_clipboard: bool = True
    redirect_drives: bool = False
    monitor_method: str = "auto"  # "auto", "wmi", "winrm"
    last_connected: str = ""
    thumbnail_file: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def is_vnc(self) -> bool:
        return (self.protocol or "rdp").strip().lower() == "vnc"

    @property
    def default_port(self) -> int:
        return 5900 if self.is_vnc else 3389

    @property
    def display_address(self) -> str:
        return f"{self.host}:{self.port}" if self.port != self.default_port else self.host

    @property
    def full_username(self) -> str:
        if self.domain and self.username and "\\" not in self.username and "@" not in self.username:
            return f"{self.domain}\\{self.username}"
        return self.username

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ServerConnection":
        if not isinstance(data, dict):
            return cls()
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields and v is not None}
        proto = str(filtered.get("protocol", "rdp")).strip().lower()
        if proto not in ("rdp", "vnc"):
            proto = "rdp"
        if "protocol" in filtered:
            filtered["protocol"] = proto
        default_port = 5900 if proto == "vnc" else 3389
        if "port" in filtered:
            try:
                p = int(filtered["port"])
                filtered["port"] = p if 1 <= p <= 65535 else default_port
            except (TypeError, ValueError):
                filtered["port"] = default_port
        elif proto == "vnc":
            filtered["port"] = 5900
        if "color_depth" in filtered:
            try:
                filtered["color_depth"] = int(filtered["color_depth"])
            except (TypeError, ValueError):
                filtered["color_depth"] = 32
        for bool_key in (
            "remember_credentials",
            "is_favorite",
            "is_pinned_monitor",
            "smart_sizing",
            "redirect_clipboard",
            "redirect_drives",
        ):
            if bool_key in filtered:
                filtered[bool_key] = bool(filtered[bool_key])
        for str_key in (
            "id",
            "name",
            "host",
            "username",
            "password",
            "domain",
            "group",
            "notes",
            "monitor_method",
            "last_connected",
            "thumbnail_file",
            "created_at",
        ):
            if str_key in filtered:
                filtered[str_key] = str(filtered[str_key])
        return cls(**filtered)


@dataclass
class PingSample:
    seq: int
    host: str
    ip: str
    success: bool
    latency_ms: Optional[float] = None
    ttl: Optional[int] = None
    error: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))


@dataclass
class PortScanItem:
    port: int
    service: str
    is_open: bool
    latency_ms: Optional[float] = None
    banner: str = ""


@dataclass
class DiskMetric:
    device: str
    label: str
    total_gb: float
    used_gb: float
    free_gb: float
    percent: float


@dataclass
class SystemMetrics:
    host: str
    source: str  # "Local (psutil)", "WMI", "WinRM"
    hostname: str = ""
    os_name: str = ""
    uptime_str: str = ""
    server_time: str = ""
    cpu_name: str = ""
    cpu_cores: int = 0
    cpu_logical: int = 0
    cpu_percent: float = 0.0
    ram_total_gb: float = 0.0
    ram_used_gb: float = 0.0
    ram_free_gb: float = 0.0
    ram_percent: float = 0.0
    net_rx_kbps: float = 0.0
    net_tx_kbps: float = 0.0
    disks: list[DiskMetric] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))
    error: str = ""


def format_net_rate(kbps: float) -> str:
    """Formats throughput in KB/s cleanly as KB/s or MB/s."""
    val = max(0.0, float(kbps))
    if val >= 1024.0:
        return f"{val / 1024.0:.2f} MB/s"
    if val >= 100.0:
        return f"{val:.0f} KB/s"
    return f"{val:.1f} KB/s"
