"""Parser for Windows .rdp files and rdp:// URIs opened from shell associations."""

from __future__ import annotations

from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

from app.core.models import ServerConnection


def _decode_rdp_bytes(raw: bytes) -> str:
    if raw.startswith(b"\xff\xfe"):
        return raw.decode("utf-16-le", errors="replace").lstrip("\ufeff")
    if raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16-be", errors="replace").lstrip("\ufeff")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    if b"\x00" in raw[:64]:
        return raw.decode("utf-16-le", errors="replace").lstrip("\ufeff")
    return raw.decode("utf-8", errors="replace")


def _split_host_port(addr: str, default_port: int = 3389) -> tuple[str, int]:
    s = (addr or "").strip()
    if not s:
        return ("", default_port)
    # Handle IPv6 [::1]:3389
    if s.startswith("["):
        end = s.find("]")
        if end != -1:
            host = s[1:end].strip()
            rest = s[end + 1 :].strip()
            if rest.startswith(":"):
                try:
                    p = int(rest[1:])
                    if 1 <= p <= 65535:
                        return (host, p)
                except ValueError:
                    pass
            return (host, default_port)
    if s.count(":") == 1:
        host_p, port_s = s.rsplit(":", 1)
        try:
            p = int(port_s.strip())
            if 1 <= p <= 65535:
                return (host_p.strip(), p)
        except ValueError:
            pass
    return (s, default_port)


def _split_user_domain(user_raw: str, domain_raw: str = "") -> tuple[str, str]:
    u = (user_raw or "").strip()
    d = (domain_raw or "").strip()
    if "\\" in u and not d:
        dom, usr = u.split("\\", 1)
        return (usr.strip(), dom.strip())
    return (u, d)


def parse_rdp_text(text: str, fallback_name: str = "") -> Optional[ServerConnection]:
    """Parses standard key:type:value lines from a .rdp file into a ServerConnection."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or clean.startswith(";"):
            continue
        parts = clean.split(":", 2)
        if len(parts) == 3:
            key, _ftype, val = parts
            fields[key.strip().lower()] = val.strip()

    addr_val = fields.get("full address") or fields.get("alternate full address") or ""
    host, port = _split_host_port(addr_val, 3389)
    if not host:
        return None

    if "server port" in fields:
        try:
            sp = int(fields["server port"])
            if 1 <= sp <= 65535:
                port = sp
        except ValueError:
            pass

    username, domain = _split_user_domain(fields.get("username", ""), fields.get("domain", ""))
    smart_sizing = fields.get("smart sizing", "1") != "0"
    redirect_clip = fields.get("redirectclipboard", "1") != "0"
    redirect_drives = fields.get("redirectdrives", "0") == "1"

    return ServerConnection(
        name=fallback_name or host,
        host=host,
        port=port,
        username=username,
        domain=domain,
        remember_credentials=False,
        smart_sizing=smart_sizing,
        redirect_clipboard=redirect_clip,
        redirect_drives=redirect_drives,
        group="Externas (.rdp)",
    )


def parse_rdp_file(path: Path) -> Optional[ServerConnection]:
    """Reads a UTF-16 LE / UTF-8 .rdp file from disk into a ServerConnection."""
    p = Path(path)
    if not p.is_file():
        return None
    try:
        raw = p.read_bytes()
    except OSError:
        return None
    text = _decode_rdp_bytes(raw)
    return parse_rdp_text(text, fallback_name=p.stem)


def parse_rdp_uri(uri: str) -> Optional[ServerConnection]:
    """Parses rdp://[user@]host[:port] or rdp://full%20address=s:host... URIs."""
    raw = (uri or "").strip()
    if not raw.lower().startswith("rdp://"):
        return None
    body = raw[6:].strip().rstrip("/")
    if not body:
        return None

    # Standard query/key-value RDP URI syntax (e.g. ms-rdp / rdp://full%20address=s:1.2.3.4&username=s:admin)
    if "=" in body and ("full%20address" in body.lower() or "full address" in body.lower()):
        fields: dict[str, str] = {}
        for chunk in body.split("&"):
            if "=" not in chunk:
                continue
            k, v = chunk.split("=", 1)
            k_dec = unquote(k).strip().lower()
            v_dec = unquote(v).strip()
            if ":" in v_dec and v_dec.split(":", 1)[0] in ("s", "i"):
                v_dec = v_dec.split(":", 1)[1]
            fields[k_dec] = v_dec
        host, port = _split_host_port(fields.get("full address", ""), 3389)
        if not host:
            return None
        username, domain = _split_user_domain(fields.get("username", ""), fields.get("domain", ""))
        return ServerConnection(
            name=host,
            host=host,
            port=port,
            username=username,
            domain=domain,
            remember_credentials=False,
            group="Externas (rdp://)",
        )

    parsed = urlparse(raw)
    host = parsed.hostname or ""
    if not host:
        return None
    port = parsed.port or 3389
    username = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    usr, dom = _split_user_domain(username)
    return ServerConnection(
        name=host,
        host=host,
        port=port,
        username=usr,
        domain=dom,
        password=password,
        remember_credentials=False,
        group="Externas (rdp://)",
    )


def parse_cli_rdp_target(argv: list[str]) -> Optional[ServerConnection]:
    """Inspects CLI arguments for an opened .rdp file path or rdp:// URI."""
    for arg in argv[1:]:
        cleaned = (arg or "").strip().strip('"')
        if not cleaned or cleaned.startswith("-"):
            continue
        if cleaned.lower().startswith("rdp://"):
            conn = parse_rdp_uri(cleaned)
            if conn is not None:
                return conn
        p = Path(cleaned)
        if p.suffix.lower() == ".rdp" and p.is_file():
            conn = parse_rdp_file(p)
            if conn is not None:
                return conn
    return None
