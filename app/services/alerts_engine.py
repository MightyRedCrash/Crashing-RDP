"""Sustained CPU/RAM spike monitor & WhatsApp alert engine embedded in Crashing-RDP."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
from pathlib import Path
import re
import socket
import ssl
import sys
import threading
import time
from typing import Optional
import urllib.error
import urllib.parse
import urllib.request

import psutil
from PySide6.QtCore import QThread, Signal

_IS_WINDOWS = sys.platform == "win32"
_DPAPI_ENTROPY = b"Crashing-RDP::CredentialVault::v1"


def _build_ssl_context() -> ssl.SSLContext:
    """Builds a TLS context combining OS roots with bundled certifi CAs (fixes Server 2012)."""
    ctx = ssl.create_default_context()
    try:
        import certifi

        ca_path = certifi.where()
        if ca_path and Path(ca_path).is_file():
            ctx.load_verify_locations(cafile=ca_path)
    except Exception:
        pass
    return ctx


def _open_url(req: urllib.request.Request, timeout: int = 12, context: Optional[ssl.SSLContext] = None):
    if context is not None:
        try:
            return urllib.request.urlopen(req, timeout=timeout, context=context)
        except TypeError as exc:
            if "context" not in str(exc):
                raise
    return urllib.request.urlopen(req, timeout=timeout)


@dataclass
class ServerTarget:
    id: str
    name: str
    host: str
    username: str = ""
    domain: str = ""
    password: str = ""

    @property
    def full_username(self) -> str:
        if self.domain and self.username and "\\" not in self.username and "@" not in self.username:
            return f"{self.domain}\\{self.username}"
        return self.username


@dataclass
class WhatsAppLine:
    label: str = ""
    provider: str = "callmebot"  # "callmebot" | "meta_cloud" | "webhook"
    phone: str = ""
    api_key: str = ""
    meta_phone_id: str = ""
    webhook_url: str = ""
    enabled: bool = True


def _normalize_line(raw: object, default_label: str = "") -> Optional[WhatsAppLine]:
    if isinstance(raw, WhatsAppLine):
        prov = (raw.provider or "callmebot").strip().lower()
        if prov not in ("callmebot", "meta_cloud", "webhook"):
            prov = "callmebot"
        return WhatsAppLine(
            label=(raw.label or default_label).strip(),
            provider=prov,
            phone=(raw.phone or "").strip(),
            api_key=(raw.api_key or "").strip(),
            meta_phone_id=(raw.meta_phone_id or "").strip(),
            webhook_url=(raw.webhook_url or "").strip(),
            enabled=bool(raw.enabled),
        )
    if isinstance(raw, dict):
        prov = str(raw.get("provider", "callmebot") or "callmebot").strip().lower()
        if prov not in ("callmebot", "meta_cloud", "webhook"):
            prov = "callmebot"
        raw_key = str(raw.get("api_key", "") or "")
        dec_key = decrypt_dpapi_secret(raw_key) if raw_key.startswith(("dpapi:", "b64:")) else raw_key
        return WhatsAppLine(
            label=str(raw.get("label", default_label) or default_label).strip(),
            provider=prov,
            phone=str(raw.get("phone", "") or "").strip(),
            api_key=dec_key,
            meta_phone_id=str(raw.get("meta_phone_id", "") or "").strip(),
            webhook_url=str(raw.get("webhook_url", "") or "").strip(),
            enabled=bool(raw.get("enabled", True)),
        )
    return None


@dataclass
class AlertConfig:
    provider: str = "callmebot"  # "callmebot" | "meta_cloud" | "webhook"
    phone: str = ""
    api_key: str = ""
    meta_phone_id: str = ""
    webhook_url: str = ""
    extra_lines: list[WhatsAppLine] = field(default_factory=list)
    cpu_enabled: bool = True
    cpu_threshold: int = 85
    ram_enabled: bool = True
    ram_threshold: int = 85
    duration_sec: int = 5
    poll_sec: int = 1
    cooldown_sec: int = 120
    notify_recovery: bool = True
    selected_server_ids: list[str] = field(default_factory=list)
    theme: str = ""
    accent: str = ""
    summary_enabled: bool = False
    summary_send_days: list[int] = field(default_factory=lambda: [0])
    summary_time: str = "09:00"
    summary_window: str = "weekend"
    summary_measure_days: list[int] = field(default_factory=lambda: [5, 6])
    summary_last_sent_slot: str = ""

    def __post_init__(self) -> None:
        normalized: list[WhatsAppLine] = []
        for idx, item in enumerate(self.extra_lines or [], start=2):
            ln = _normalize_line(item, default_label=f"Línea {idx}")
            if ln is not None:
                normalized.append(ln)
        self.extra_lines = normalized


def encrypt_dpapi_secret(plain: str) -> str:
    if not plain:
        return ""
    if not _IS_WINDOWS:
        return "b64:" + base64.b64encode(plain.encode("utf-8")).decode("ascii")
    try:
        import win32crypt  # type: ignore

        blob = win32crypt.CryptProtectData(plain.encode("utf-8"), "CrashingAlerts", None, None, None, 0x01)
        return "dpapi:" + base64.b64encode(blob).decode("ascii")
    except Exception:
        return ""


def decrypt_dpapi_secret(encoded: str) -> str:
    if not encoded:
        return ""
    if encoded.startswith("b64:"):
        try:
            return base64.b64decode(encoded[4:].encode("ascii")).decode("utf-8")
        except Exception:
            return ""
    raw_b64 = encoded[6:] if encoded.startswith("dpapi:") else encoded
    if not _IS_WINDOWS:
        return ""
    try:
        import win32crypt  # type: ignore

        blob = base64.b64decode(raw_b64.encode("ascii"))
        try:
            _, dec = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
            return dec.decode("utf-8")
        except Exception:
            _, dec = win32crypt.CryptUnprotectData(blob, _DPAPI_ENTROPY, None, None, 0)
            return dec.decode("utf-8")
    except Exception:
        return ""


def _clean_weekday_list(raw_val: object, default: list[int]) -> list[int]:
    if not isinstance(raw_val, list):
        return list(default)
    cleaned: list[int] = []
    for x in raw_val:
        try:
            v = int(x)
            if 0 <= v <= 6 and v not in cleaned:
                cleaned.append(v)
        except Exception:
            continue
    return sorted(cleaned)


def _clean_hhmm(raw_val: object, default: str = "09:00") -> str:
    txt = str(raw_val or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", txt)
    if not m:
        return default
    hh = max(0, min(23, int(m.group(1))))
    mm = max(0, min(59, int(m.group(2))))
    return f"{hh:02d}:{mm:02d}"


def load_alert_config(base_dir: Path, allow_legacy_fallback: bool = True) -> AlertConfig:
    d = Path(base_dir)
    cfg_path = d / "alerts_config.json"
    if not cfg_path.exists() and allow_legacy_fallback:
        for cand in (
            Path(r"c:\Desarrollos-IA\Crashing-Alerts\dist\data\alerts_config.json"),
            Path(r"c:\Desarrollos-IA\Crashing-Alerts\data\alerts_config.json"),
        ):
            if cand.exists():
                cfg_path = cand
                break
    if not cfg_path.exists():
        return AlertConfig()
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AlertConfig()
        prov = str(raw.get("provider", "callmebot")).strip().lower()
        if prov not in ("callmebot", "meta_cloud", "webhook"):
            prov = "callmebot"
        win_kind = str(raw.get("summary_window", "weekend") or "weekend").strip().lower()
        if win_kind not in ("weekend", "last_24h", "last_48h", "last_7d", "workweek", "custom_days"):
            win_kind = "weekend"
        raw_extra = raw.get("extra_lines", [])
        extra_lines: list[WhatsAppLine] = []
        if isinstance(raw_extra, list):
            for idx, item in enumerate(raw_extra, start=2):
                ln = _normalize_line(item, default_label=f"Línea {idx}")
                if ln is not None:
                    extra_lines.append(ln)
        return AlertConfig(
            provider=prov,
            phone=str(raw.get("phone", "") or "").strip(),
            api_key=decrypt_dpapi_secret(str(raw.get("api_key", "") or "")),
            meta_phone_id=str(raw.get("meta_phone_id", "") or "").strip(),
            webhook_url=str(raw.get("webhook_url", "") or "").strip(),
            extra_lines=extra_lines,
            cpu_enabled=bool(raw.get("cpu_enabled", True)),
            cpu_threshold=max(10, min(100, int(raw.get("cpu_threshold", 85)))),
            ram_enabled=bool(raw.get("ram_enabled", True)),
            ram_threshold=max(10, min(100, int(raw.get("ram_threshold", 85)))),
            duration_sec=max(1, min(600, int(raw.get("duration_sec", 5)))),
            poll_sec=1 if int(raw.get("poll_sec", 1)) <= 1 else 2,
            cooldown_sec=max(10, min(3600, int(raw.get("cooldown_sec", 120)))),
            notify_recovery=bool(raw.get("notify_recovery", True)),
            selected_server_ids=[str(x) for x in raw.get("selected_server_ids", []) if x],
            theme=str(raw.get("theme", "") or "").strip().lower(),
            accent=str(raw.get("accent", "") or "").strip().lower(),
            summary_enabled=bool(raw.get("summary_enabled", False)),
            summary_send_days=_clean_weekday_list(raw.get("summary_send_days"), [0]),
            summary_time=_clean_hhmm(raw.get("summary_time", "09:00")),
            summary_window=win_kind,
            summary_measure_days=_clean_weekday_list(raw.get("summary_measure_days"), [5, 6]),
            summary_last_sent_slot=str(raw.get("summary_last_sent_slot", "") or "").strip(),
        )
    except Exception:
        return AlertConfig()


def save_alert_config(cfg: AlertConfig, base_dir: Path) -> bool:
    d = Path(base_dir)
    try:
        d.mkdir(parents=True, exist_ok=True)
        payload = asdict(cfg)
        payload["api_key"] = encrypt_dpapi_secret(cfg.api_key) if cfg.api_key else ""
        enc_extras = []
        for ln in cfg.extra_lines:
            ld = asdict(ln)
            ld["api_key"] = encrypt_dpapi_secret(ln.api_key) if ln.api_key else ""
            enc_extras.append(ld)
        payload["extra_lines"] = enc_extras
        tmp = d / "alerts_config.tmp"
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(d / "alerts_config.json")
        return True
    except Exception:
        return False


def is_local_host(host: str) -> bool:
    h = (host or "").strip().lower()
    if h in {"", "localhost", "127.0.0.1", "::1", "."}:
        return True
    try:
        if h == socket.gethostname().lower() or h == socket.getfqdn().lower():
            return True
    except Exception:
        pass
    return False


def _digits_only(phone: str) -> str:
    return "".join(ch for ch in (phone or "") if ch.isdigit())


def _strip_html(raw_text: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw_text or "")
    return re.sub(r"\s+", " ", txt).strip()


def get_active_whatsapp_lines(cfg: AlertConfig) -> list[WhatsAppLine]:
    """Returns primary WhatsApp line plus any enabled additional recipient lines."""
    lines: list[WhatsAppLine] = [
        WhatsAppLine(
            label="Línea 1",
            provider=cfg.provider,
            phone=cfg.phone,
            api_key=cfg.api_key,
            meta_phone_id=cfg.meta_phone_id,
            webhook_url=cfg.webhook_url,
            enabled=True,
        )
    ]
    for idx, ln in enumerate(cfg.extra_lines, start=2):
        if not ln.enabled:
            continue
        if ln.phone.strip() or ln.webhook_url.strip():
            lines.append(
                WhatsAppLine(
                    label=ln.label.strip() or f"Línea {idx}",
                    provider=ln.provider,
                    phone=ln.phone,
                    api_key=ln.api_key,
                    meta_phone_id=ln.meta_phone_id,
                    webhook_url=ln.webhook_url,
                    enabled=True,
                )
            )
    return lines


def _send_to_line(
    line: WhatsAppLine,
    text: str,
    ssl_ctx: ssl.SSLContext,
    payload_extra: Optional[dict] = None,
) -> tuple[bool, str]:
    prov = (line.provider or "callmebot").strip().lower()
    digits = _digits_only(line.phone)

    try:
        if prov == "callmebot":
            if not digits:
                return False, "Falta el número de WhatsApp destino (ej: +54911...)."
            if not line.api_key.strip():
                return False, "Falta la API Key de CallMeBot."
            qs = urllib.parse.urlencode(
                {
                    "phone": digits,
                    "text": text,
                    "apikey": line.api_key.strip(),
                },
                encoding="utf-8",
            )
            url = f"https://api.callmebot.com/whatsapp.php?{qs}"
            req = urllib.request.Request(url, method="GET", headers={"User-Agent": "Crashing-Alerts/1.0"})
            with _open_url(req, timeout=12, context=ssl_ctx) as resp:
                code = getattr(resp, "status", 200)
                raw_body = resp.read().decode("utf-8", errors="replace")
                clean_body = _strip_html(raw_body)
                low = clean_body.lower()
                if code < 400 and ("message queued" in low or "message sent" in low):
                    return True, f"CallMeBot OK: {clean_body[:160]}"
                return False, f"CallMeBot rechazó el envío (HTTP {code}): {clean_body[:180]}"

        if prov == "meta_cloud":
            if not digits:
                return False, "Falta el número de WhatsApp destino."
            if not line.meta_phone_id.strip():
                return False, "Falta el Phone Number ID de Meta."
            if not line.api_key.strip():
                return False, "Falta el Access Token (Bearer) de Meta."
            url = f"https://graph.facebook.com/v21.0/{line.meta_phone_id.strip()}/messages"
            data = {
                "messaging_product": "whatsapp",
                "to": digits,
                "type": "text",
                "text": {"body": text},
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(data).encode("utf-8"),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {line.api_key.strip()}",
                },
            )
            with _open_url(req, timeout=12, context=ssl_ctx) as resp:
                code = getattr(resp, "status", 200)
                return True, f"Enviado vía Meta Cloud API (HTTP {code})"

        if prov == "webhook":
            url = line.webhook_url.strip()
            if not url.lower().startswith(("http://", "https://")):
                return False, "Falta una URL válida (http:// o https://) para el Webhook."
            data = {"phone": line.phone.strip(), "message": text}
            if payload_extra:
                data.update(payload_extra)
            headers = {"Content-Type": "application/json", "User-Agent": "Crashing-Alerts/1.0"}
            if line.api_key.strip():
                headers["Authorization"] = f"Bearer {line.api_key.strip()}"
            req = urllib.request.Request(
                url,
                data=json.dumps(data).encode("utf-8"),
                method="POST",
                headers=headers,
            )
            with _open_url(req, timeout=12, context=ssl_ctx) as resp:
                code = getattr(resp, "status", 200)
                return True, f"Webhook OK (HTTP {code})"

        return False, f"Proveedor desconocido: {prov}"
    except urllib.error.HTTPError as exc:
        try:
            err_body = exc.read().decode("utf-8", errors="replace").strip()[:160]
        except Exception:
            err_body = str(exc)
        return False, f"HTTP {exc.code}: {err_body}"
    except Exception as exc:
        return False, f"Error de envío: {exc}"


def send_whatsapp_message(
    cfg: AlertConfig,
    text: str,
    payload_extra: Optional[dict] = None,
    single_line: Optional[WhatsAppLine] = None,
) -> tuple[bool, str]:
    """Dispatches WhatsApp message to configured recipient line(s) via CallMeBot, Meta Cloud, or Webhook."""
    ssl_ctx = _build_ssl_context()
    if single_line is not None:
        return _send_to_line(single_line, text, ssl_ctx, payload_extra=payload_extra)

    lines = get_active_whatsapp_lines(cfg)
    if len(lines) == 1:
        return _send_to_line(lines[0], text, ssl_ctx, payload_extra=payload_extra)

    any_ok = False
    details: list[str] = []
    for idx, ln in enumerate(lines):
        if idx > 0:
            time.sleep(0.25)
        ok, detail = _send_to_line(ln, text, ssl_ctx, payload_extra=payload_extra)
        if ok:
            any_ok = True
        lbl = ln.label.strip() or f"Línea {idx + 1}"
        details.append(f"[{lbl}] {detail}")
    return any_ok, " | ".join(details)


def _format_server_label(server_name: str, host: str) -> str:
    """Formats server display name with host when distinct."""
    if host and host.lower() != server_name.lower():
        return f"{server_name} ({host})"
    return server_name


def build_spike_alert_message(
    server_name: str,
    host: str,
    cpu_pct: float,
    ram_pct: float,
    cpu_threshold: int,
    ram_threshold: int,
    cpu_alert: bool,
    ram_alert: bool,
    duration_sec: float,
    timestamp_str: str,
) -> str:
    """Builds the WhatsApp alert message with real current CPU/RAM percentages."""
    srv_label = _format_server_label(server_name, host)
    if cpu_alert and ram_alert:
        headline = (
            f"Servidor {srv_label} sobrepasó Procesador/CPU ({cpu_pct:.1f}%, umbral {cpu_threshold}%) "
            f"y Memoria RAM ({ram_pct:.1f}%, umbral {ram_threshold}%)."
        )
    elif cpu_alert:
        headline = (
            f"Servidor {srv_label} sobrepasó Procesador/CPU: actual {cpu_pct:.1f}% "
            f"(umbral {cpu_threshold}%)."
        )
    else:
        headline = (
            f"Servidor {srv_label} sobrepasó Memoria RAM: actual {ram_pct:.1f}% "
            f"(umbral {ram_threshold}%)."
        )
    return (
        f"Mensaje automático enviado por Crashing Alerts!\n"
        f"{headline}\n"
        f"Estado actual: Procesador/CPU {cpu_pct:.1f}% | Memoria RAM {ram_pct:.1f}%\n"
        f"Duración sostenida: {duration_sec:.1f}s | Hora: {timestamp_str}"
    )


def build_recovery_message(
    server_name: str,
    host: str,
    metric_label: str,
    cpu_pct: float,
    ram_pct: float,
    timestamp_str: str,
) -> str:
    """Builds the WhatsApp recovery message with current CPU/RAM percentages."""
    srv_label = _format_server_label(server_name, host)
    return (
        f"Mensaje automático enviado por Crashing Alerts!\n"
        f"Servidor {srv_label} normalizó {metric_label}.\n"
        f"Estado actual: Procesador/CPU {cpu_pct:.1f}% | Memoria RAM {ram_pct:.1f}%\n"
        f"Hora: {timestamp_str}"
    )


@dataclass
class _MetricTrackState:
    spike_start_mono: Optional[float] = None
    in_alert: bool = False
    recovery_start_mono: Optional[float] = None
    last_alert_mono: Optional[float] = None


class SpikeTracker:
    """Pure state machine detecting sustained CPU/RAM spikes >= duration_sec without transient spam."""

    def __init__(self) -> None:
        self._states: dict[tuple[str, str], _MetricTrackState] = {}

    def reset(self) -> None:
        self._states.clear()

    def evaluate(
        self,
        server_id: str,
        metric: str,
        value_pct: float,
        threshold_pct: float,
        duration_sec: float,
        cooldown_sec: float,
        notify_recovery: bool,
        now_mono: Optional[float] = None,
    ) -> tuple[str, float]:
        now = time.monotonic() if now_mono is None else float(now_mono)
        key = (server_id, metric)
        st = self._states.setdefault(key, _MetricTrackState())

        if value_pct >= threshold_pct:
            st.recovery_start_mono = None
            if st.spike_start_mono is None:
                st.spike_start_mono = now
            elapsed = max(0.0, now - st.spike_start_mono)
            if elapsed >= duration_sec:
                if st.last_alert_mono is None or (now - st.last_alert_mono) >= cooldown_sec:
                    st.in_alert = True
                    st.last_alert_mono = now
                    return "alert", elapsed
            return "none", elapsed

        st.spike_start_mono = None
        if st.in_alert and notify_recovery:
            recover_floor = max(0.0, float(threshold_pct) - 5.0)
            if value_pct <= recover_floor:
                if st.recovery_start_mono is None:
                    st.recovery_start_mono = now
                if (now - st.recovery_start_mono) >= 5.0:
                    st.in_alert = False
                    st.recovery_start_mono = None
                    return "recovered", 0.0
            else:
                st.recovery_start_mono = None
        else:
            st.recovery_start_mono = None
        return "none", 0.0


def _wmi_cred_variants(target: ServerTarget) -> list[tuple[Optional[str], Optional[str], str]]:
    pwd = target.password or None
    raw_user = (target.full_username or "").strip()
    if not raw_user or not pwd:
        return [(None, None, "")]
    variants: list[tuple[Optional[str], Optional[str], str]] = []
    if "\\" in raw_user:
        dom, usr = raw_user.split("\\", 1)
        variants.append((usr.strip(), pwd, f"ntlmdomain:{dom.strip()}"))
        variants.append((raw_user, pwd, ""))
    elif "@" in raw_user:
        usr, dom = raw_user.split("@", 1)
        variants.append((raw_user, pwd, ""))
        if dom.strip():
            variants.append((usr.strip(), pwd, f"ntlmdomain:{dom.strip()}"))
    else:
        variants.append((raw_user, pwd, ""))
        variants.append((f"{target.host}\\{raw_user}", pwd, ""))
    return variants


class ServerAlertWorker(QThread):
    """Per-server lightweight polling worker (persistent WMI or local psutil) + sustained spike detector."""

    sample_ready = Signal(str, float, float, float, float, str)
    alert_event = Signal(str, str, str)

    def __init__(self, target: ServerTarget, cfg: AlertConfig, metrics_store=None, parent=None) -> None:
        super().__init__(parent)
        self.target = target
        self.cfg = cfg
        self._metrics_store = metrics_store
        self._stop_flag = False
        self._tracker = SpikeTracker()
        self._svc = None

    def stop(self) -> None:
        self._stop_flag = True

    def _connect_wmi(self):
        import win32com.client

        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        last_exc: Optional[Exception] = None
        for user, pwd, auth in _wmi_cred_variants(self.target):
            if self._stop_flag:
                return None
            try:
                svc = locator.ConnectServer(self.target.host, "root\\cimv2", user, pwd, "", auth, 0x80)
                svc.Security_.ImpersonationLevel = 3
                svc.Security_.AuthenticationLevel = 6  # PktPrivacy
                return svc
            except Exception as exc:
                last_exc = exc
        raise last_exc or RuntimeError("WMI ConnectServer falló")

    def _poll_sample_winrm(self) -> tuple[float, float]:
        """Polls remote Windows CPU and RAM percentage via pywinrm from Linux/macOS."""
        try:
            import winrm
        except ImportError as exc:
            raise RuntimeError(
                "Instala 'pywinrm' en el entorno Unix (pip install pywinrm) para monitorear servidores remotos."
            ) from exc

        ps = (
            "$ErrorActionPreference='Stop';"
            "$cpu=(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average;"
            "$os=Get-CimInstance Win32_OperatingSystem;"
            "$tot=[double]$os.TotalVisibleMemorySize;"
            "$free=[double]$os.FreePhysicalMemory;"
            "$ram=if($tot -gt 0){(($tot-$free)/$tot)*100.0}else{0.0};"
            "Write-Output ('{0:F1}|{1:F1}' -f [double]$cpu, $ram)"
        )
        sess = winrm.Session(
            f"http://{self.target.host}:5985/wsman",
            auth=(self.target.full_username, self.target.password),
            transport="ntlm",
            read_timeout_sec=10,
            operation_timeout_sec=8,
        )
        r = sess.run_ps(ps)
        if r.status_code != 0:
            err = (r.std_err or b"").decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Error WinRM al consultar {self.target.host}: {err or r.status_code}")
        out = (r.std_out or b"").decode("utf-8", errors="replace").strip().splitlines()
        for line in reversed(out):
            if "|" in line:
                c_s, r_s = line.strip().replace(",", ".").split("|", 1)
                return round(float(c_s), 1), round(float(r_s), 1)
        raise RuntimeError(f"Respuesta WinRM inesperada de {self.target.host}")

    def _poll_sample(self) -> tuple[float, float]:
        if is_local_host(self.target.host):
            cpu_pct = float(psutil.cpu_percent(interval=0.2))
            ram_pct = float(psutil.virtual_memory().percent)
            return round(cpu_pct, 1), round(ram_pct, 1)

        if not _IS_WINDOWS:
            return self._poll_sample_winrm()

        if self._svc is None:
            self._svc = self._connect_wmi()

        try:
            loads: list[float] = []
            for p in self._svc.ExecQuery("SELECT LoadPercentage FROM Win32_Processor"):
                if p.LoadPercentage is not None:
                    loads.append(float(p.LoadPercentage))
            cpu_pct = round(sum(loads) / len(loads), 1) if loads else 0.0

            ram_pct = 0.0
            for os_obj in self._svc.ExecQuery("SELECT TotalVisibleMemorySize, FreePhysicalMemory FROM Win32_OperatingSystem"):
                tot = float(os_obj.TotalVisibleMemorySize or 0)
                free = float(os_obj.FreePhysicalMemory or 0)
                if tot > 0:
                    ram_pct = round(((tot - free) / tot) * 100.0, 1)
                break
            return cpu_pct, ram_pct
        except Exception:
            self._svc = None
            raise

    def _dispatch_whatsapp(self, text: str, extra: dict) -> None:
        if self._stop_flag:
            return
        self.alert_event.emit(self.target.id, "info", f"Enviando alerta a WhatsApp ({self.target.name})...")

        def _send() -> None:
            ok, detail = send_whatsapp_message(self.cfg, text, payload_extra=extra)
            lvl = "ok" if ok else "error"
            self.alert_event.emit(self.target.id, lvl, f"{self.target.name}: {detail}")

        threading.Thread(target=_send, daemon=True).start()

    def run(self) -> None:
        com_inited = False
        if _IS_WINDOWS and not is_local_host(self.target.host):
            try:
                import pythoncom

                pythoncom.CoInitialize()
                com_inited = True
            except Exception:
                com_inited = False

        try:
            while not self._stop_flag:
                t_start = time.monotonic()
                try:
                    cpu_pct, ram_pct = self._poll_sample()
                    now = time.monotonic()

                    cpu_evt, cpu_el = ("none", 0.0)
                    ram_evt, ram_el = ("none", 0.0)
                    if self.cfg.cpu_enabled:
                        cpu_evt, cpu_el = self._tracker.evaluate(
                            self.target.id,
                            "CPU",
                            cpu_pct,
                            self.cfg.cpu_threshold,
                            self.cfg.duration_sec,
                            self.cfg.cooldown_sec,
                            self.cfg.notify_recovery,
                            now_mono=now,
                        )
                    if self.cfg.ram_enabled:
                        ram_evt, ram_el = self._tracker.evaluate(
                            self.target.id,
                            "RAM",
                            ram_pct,
                            self.cfg.ram_threshold,
                            self.cfg.duration_sec,
                            self.cfg.cooldown_sec,
                            self.cfg.notify_recovery,
                            now_mono=now,
                        )

                    ts_now = datetime.now().strftime("%H:%M:%S")
                    cpu_al = cpu_evt == "alert"
                    ram_al = ram_evt == "alert"
                    if self._metrics_store is not None:
                        self._metrics_store.record_sample(
                            self.target.id,
                            self.target.name,
                            self.target.host,
                            cpu_pct,
                            ram_pct,
                            cpu_spike=cpu_al,
                            ram_spike=ram_al,
                        )
                    if cpu_al or ram_al:
                        dur = max(cpu_el if cpu_al else 0.0, ram_el if ram_al else 0.0)
                        metric_tag = "CPU+RAM" if (cpu_al and ram_al) else ("CPU" if cpu_al else "RAM")
                        msg = build_spike_alert_message(
                            self.target.name,
                            self.target.host,
                            cpu_pct,
                            ram_pct,
                            self.cfg.cpu_threshold,
                            self.cfg.ram_threshold,
                            cpu_al,
                            ram_al,
                            dur,
                            ts_now,
                        )
                        parts_evt = []
                        if cpu_al:
                            parts_evt.append(f"CPU {cpu_pct:.1f}%")
                        if ram_al:
                            parts_evt.append(f"RAM {ram_pct:.1f}%")
                        self.alert_event.emit(
                            self.target.id,
                            "alert",
                            f"[ALERTA] PICO {metric_tag} en {self.target.name}: {' | '.join(parts_evt)} sostenido {dur:.1f}s",
                        )
                        self._dispatch_whatsapp(
                            msg,
                            {
                                "server": self.target.name,
                                "host": self.target.host,
                                "metric": metric_tag,
                                "cpu_pct": round(cpu_pct, 1),
                                "ram_pct": round(ram_pct, 1),
                                "cpu_threshold": self.cfg.cpu_threshold,
                                "ram_threshold": self.cfg.ram_threshold,
                                "duration_sec": round(dur, 1),
                            },
                        )

                    cpu_rec = cpu_evt == "recovered"
                    ram_rec = ram_evt == "recovered"
                    if cpu_rec or ram_rec:
                        if cpu_rec and ram_rec:
                            rec_label = "Procesador/CPU y Memoria RAM"
                            rec_tag = "CPU+RAM"
                        elif cpu_rec:
                            rec_label = "Procesador/CPU"
                            rec_tag = "CPU"
                        else:
                            rec_label = "Memoria RAM"
                            rec_tag = "RAM"
                        msg = build_recovery_message(
                            self.target.name,
                            self.target.host,
                            rec_label,
                            cpu_pct,
                            ram_pct,
                            ts_now,
                        )
                        self.alert_event.emit(
                            self.target.id,
                            "ok",
                            f"[OK] {rec_label} normalizada en {self.target.name}: CPU {cpu_pct:.1f}% | RAM {ram_pct:.1f}%",
                        )
                        self._dispatch_whatsapp(
                            msg,
                            {
                                "server": self.target.name,
                                "host": self.target.host,
                                "metric": rec_tag,
                                "status": "recovered",
                                "cpu_pct": round(cpu_pct, 1),
                                "ram_pct": round(ram_pct, 1),
                            },
                        )

                    state_lbl = "Normal"
                    if cpu_el > 0 or ram_el > 0:
                        top_el = max(cpu_el, ram_el)
                        if top_el >= self.cfg.duration_sec:
                            state_lbl = f"ALERTA ({top_el:.1f}s)"
                        else:
                            state_lbl = f"Pico {top_el:.1f}s / {self.cfg.duration_sec}s"

                    self.sample_ready.emit(self.target.id, cpu_pct, ram_pct, cpu_el, ram_el, state_lbl)
                except Exception as exc:
                    err_line = (str(exc).splitlines() or ["Error WMI"])[0][:90]
                    self.sample_ready.emit(self.target.id, -1.0, -1.0, 0.0, 0.0, f"Error: {err_line}")

                target_ms = max(400, int(self.cfg.poll_sec * 1000))
                elapsed_ms = int((time.monotonic() - t_start) * 1000)
                rem_ms = max(150, target_ms - elapsed_ms)
                slept = 0
                while slept < rem_ms and not self._stop_flag:
                    step = min(100, rem_ms - slept)
                    self.msleep(step)
                    slept += step
        finally:
            if self._metrics_store is not None:
                try:
                    self._metrics_store.flush()
                except Exception:
                    pass
            self._svc = None
            if com_inited:
                try:
                    import pythoncom

                    pythoncom.CoUninitialize()
                except Exception:
                    pass
