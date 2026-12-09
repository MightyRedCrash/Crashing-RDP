"""Encrypted text-file (.crdp.txt) portable profile export & import across machines and OSes."""

from __future__ import annotations

import base64
from dataclasses import asdict
from datetime import datetime
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import textwrap
from typing import Any, Optional

from app.core.models import ServerConnection
from app.core.notes_store import ServerNotesStore
from app.core.settings import AppSettings, VALID_ACCENTS, VALID_REFRESH_SECS, VALID_THEMES
from app.core.storage import ConnectionStore
from app.core.version import APP_VERSION

PROFILE_BEGIN = "-----BEGIN CRASHING-RDP PROFILE v1-----"
PROFILE_END = "-----END CRASHING-RDP PROFILE v1-----"
_MAGIC = b"CRDPv1\x00\x01"
_KDF_SALT_CONTEXT = b"::CrashingRDP::ProfileTransfer::v1"
_PBKDF2_ITERS = 120_000


def _derive_keys(passphrase: str, salt: bytes) -> tuple[bytes, bytes]:
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        passphrase.encode("utf-8"),
        salt + _KDF_SALT_CONTEXT,
        _PBKDF2_ITERS,
        dklen=64,
    )
    return dk[:32], dk[32:]


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _encrypt_payload(payload: dict[str, Any], passphrase: str) -> str:
    if len(passphrase or "") < 4:
        raise ValueError("La contraseña maestra debe tener al menos 4 caracteres.")

    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(passphrase, salt)

    plain_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stream = _keystream(enc_key, nonce, len(plain_bytes))
    ct = bytes(a ^ b for a, b in zip(plain_bytes, stream))

    body = _MAGIC + salt + nonce + ct
    tag = hmac.new(mac_key, body, hashlib.sha256).digest()
    b64 = base64.b64encode(body + tag).decode("ascii")
    wrapped = "\n".join(textwrap.wrap(b64, 76))
    exported_at = payload.get("exported_at", "")
    return (
        f"{PROFILE_BEGIN}\n"
        f"App: Crashing-RDP {APP_VERSION} (Crashing Games)\n"
        f"Exported: {exported_at}\n"
        f"Payload-Format: pbkdf2-sha256-ctr-hmac-v1\n\n"
        f"{wrapped}\n"
        f"{PROFILE_END}\n"
    )


def decrypt_profile_text(text: str, passphrase: str) -> dict[str, Any]:
    """Validates and decrypts an armored .crdp.txt profile using the supplied passphrase."""
    if not passphrase:
        raise ValueError("Ingresá la contraseña maestra para descifrar el perfil.")

    raw_text = (text or "").replace("\r\n", "\n")
    start_idx = raw_text.find(PROFILE_BEGIN)
    end_idx = raw_text.find(PROFILE_END)
    if start_idx < 0 or end_idx <= start_idx:
        raise ValueError("El archivo no tiene un formato de perfil Crashing-RDP válido.")

    inner = raw_text[start_idx + len(PROFILE_BEGIN) : end_idx].lstrip("\n")
    b64_lines = []
    past_headers = False
    for line in inner.splitlines():
        stripped = line.strip()
        if not stripped:
            past_headers = True
            continue
        if not past_headers and ":" in stripped:
            continue
        past_headers = True
        b64_lines.append(stripped)

    if not b64_lines:
        raise ValueError("El archivo de perfil está vacío o dañado.")

    try:
        blob = base64.b64decode("".join(b64_lines), validate=True)
    except Exception as exc:
        raise ValueError("El contenido codificado del perfil está corrupto.") from exc

    min_len = len(_MAGIC) + 16 + 16 + 32 + 2
    if len(blob) < min_len or not blob.startswith(_MAGIC):
        raise ValueError("Cabecera de perfil desconocida o archivo incompleto.")

    body = blob[:-32]
    tag = blob[-32:]
    offset = len(_MAGIC)
    salt = body[offset : offset + 16]
    nonce = body[offset + 16 : offset + 32]
    ct = body[offset + 32 :]

    enc_key, mac_key = _derive_keys(passphrase, salt)
    expected_tag = hmac.new(mac_key, body, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Contraseña maestra incorrecta o archivo de perfil modificado.")

    stream = _keystream(enc_key, nonce, len(ct))
    plain_bytes = bytes(a ^ b for a, b in zip(ct, stream))
    try:
        parsed = json.loads(plain_bytes.decode("utf-8"))
    except Exception as exc:
        raise ValueError("No se pudo interpretar el contenido JSON del perfil.") from exc

    if not isinstance(parsed, dict) or parsed.get("format") != "crashing-rdp-profile":
        raise ValueError("El archivo descifrado no corresponde a un perfil de Crashing-RDP.")
    return parsed


def export_profile_text(
    store: ConnectionStore,
    settings: AppSettings,
    passphrase: str,
    include_alerts: bool = True,
    include_notes: bool = True,
) -> tuple[str, dict[str, int]]:
    """Serializes connections (with decrypted secrets), settings, notes, and alerts into armored text."""
    connections_data = []
    notes_data: dict[str, dict[str, Any]] = {}
    notes_store = ServerNotesStore(store.base_dir) if include_notes else None

    for conn in store.all():
        d = conn.to_dict()
        if conn.remember_credentials and conn.password:
            d["password"] = conn.password
        else:
            d["password"] = ""
        connections_data.append(d)
        if notes_store is not None:
            loaded_note = notes_store.load(conn.id)
            if loaded_note.get("notes") or loaded_note.get("clipboard_history"):
                notes_data[conn.id] = loaded_note

    settings_data = {
        "theme": settings.theme,
        "accent": settings.accent,
        "refresh_sec": settings.refresh_sec,
        "local_pinned": settings.local_pinned,
        "tile_sizes": settings.tile_sizes,
        "tile_order": settings.tile_order,
        "window_geometry": settings.window_geometry,
        "window_maximized": settings.window_maximized,
        "sidebar_expanded": settings.sidebar_expanded,
    }

    alerts_data: Optional[dict[str, Any]] = None
    if include_alerts:
        try:
            from app.services.alerts_engine import load_alert_config

            cfg = load_alert_config(store.base_dir, allow_legacy_fallback=False)
            alerts_data = asdict(cfg)
        except Exception:
            alerts_data = None

    payload = {
        "format": "crashing-rdp-profile",
        "schema_version": 1,
        "app_version": APP_VERSION,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "connections": connections_data,
        "settings": settings_data,
        "notes": notes_data,
        "alerts": alerts_data,
    }
    armored = _encrypt_payload(payload, passphrase)
    stats = {
        "connections": len(connections_data),
        "notes": len(notes_data),
        "alerts_included": 1 if alerts_data is not None else 0,
    }
    return armored, stats


def export_profile_to_file(
    file_path: Path,
    store: ConnectionStore,
    settings: AppSettings,
    passphrase: str,
    include_alerts: bool = True,
    include_notes: bool = True,
) -> dict[str, int]:
    """Exports an encrypted portable profile file atomically."""
    armored, stats = export_profile_text(
        store=store,
        settings=settings,
        passphrase=passphrase,
        include_alerts=include_alerts,
        include_notes=include_notes,
    )
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(armored, encoding="utf-8")
    tmp.replace(target)
    return stats


def _remap_server_ids(ids: list[str], id_map: dict[str, str]) -> list[str]:
    out = []
    seen = set()
    for raw in ids:
        mapped = id_map.get(str(raw), str(raw))
        if mapped and mapped not in seen:
            seen.add(mapped)
            out.append(mapped)
    return out


def _apply_settings_dict(settings: AppSettings, raw: dict[str, Any], id_map: dict[str, str]) -> None:
    if not isinstance(raw, dict):
        return
    t = str(raw.get("theme", settings.theme)).lower()
    if t in VALID_THEMES:
        settings.theme = t
    a = str(raw.get("accent", settings.accent)).lower()
    if a in VALID_ACCENTS:
        settings.accent = a
    try:
        r = int(raw.get("refresh_sec", settings.refresh_sec) or 2)
        if r in VALID_REFRESH_SECS:
            settings.refresh_sec = r
    except (TypeError, ValueError):
        pass
    if "local_pinned" in raw:
        settings.local_pinned = bool(raw["local_pinned"])
    if "window_maximized" in raw:
        settings.window_maximized = bool(raw["window_maximized"])
    if "sidebar_expanded" in raw:
        settings.sidebar_expanded = bool(raw["sidebar_expanded"])
    geom = raw.get("window_geometry")
    if isinstance(geom, list) and len(geom) == 4:
        try:
            gx, gy, gw, gh = int(geom[0]), int(geom[1]), int(geom[2]), int(geom[3])
            settings.window_geometry = [gx, gy, max(960, min(7680, gw)), max(640, min(4320, gh))]
        except (TypeError, ValueError):
            pass
    raw_sizes = raw.get("tile_sizes")
    if isinstance(raw_sizes, dict):
        mapped_sizes = dict(settings.tile_sizes)
        for sid, pair in raw_sizes.items():
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                try:
                    target_sid = id_map.get(str(sid), str(sid))
                    mapped_sizes[target_sid] = [
                        max(240, min(3840, int(pair[0]))),
                        max(220, min(1600, int(pair[1]))),
                    ]
                except (TypeError, ValueError):
                    continue
        settings.tile_sizes = mapped_sizes
    raw_order = raw.get("tile_order")
    if isinstance(raw_order, list):
        settings.tile_order = _remap_server_ids([str(x) for x in raw_order], id_map)
    settings.save()


def import_profile_from_text(
    text: str,
    store: ConnectionStore,
    settings: AppSettings,
    passphrase: str,
    mode: str = "merge",
) -> dict[str, int]:
    """Decrypts an armored profile and applies it to the local store, settings, notes, and alerts."""
    payload = decrypt_profile_text(text, passphrase)
    replace_all = (mode or "merge").strip().lower() == "replace"

    raw_conns = payload.get("connections", [])
    if not isinstance(raw_conns, list):
        raw_conns = []

    imported_conns: list[ServerConnection] = []
    for item in raw_conns:
        if not isinstance(item, dict):
            continue
        try:
            imported_conns.append(ServerConnection.from_dict(item))
        except Exception:
            continue

    id_map: dict[str, str] = {}
    if replace_all:
        for old in list(store._connections):
            if old.id not in {c.id for c in imported_conns}:
                ServerNotesStore(store.base_dir).delete_server_data(old.id)
        store._connections = imported_conns
        for c in imported_conns:
            id_map[c.id] = c.id
        store.save()
    else:
        existing_by_id = {c.id: c for c in store._connections}
        existing_by_addr = {(c.host.strip().lower(), int(c.port)): c for c in store._connections}
        updated_list = list(store._connections)
        for imp in imported_conns:
            target = existing_by_id.get(imp.id)
            if target is None:
                target = existing_by_addr.get((imp.host.strip().lower(), int(imp.port)))
            if target is not None:
                orig_id = imp.id
                imp.id = target.id
                if target.thumbnail_file and not imp.thumbnail_file:
                    imp.thumbnail_file = target.thumbnail_file
                idx = updated_list.index(target)
                updated_list[idx] = imp
                id_map[orig_id] = imp.id
            else:
                updated_list.append(imp)
                existing_by_id[imp.id] = imp
                existing_by_addr[(imp.host.strip().lower(), int(imp.port))] = imp
                id_map[imp.id] = imp.id
        store._connections = updated_list
        store.save()

    settings_dict = payload.get("settings")
    if isinstance(settings_dict, dict):
        if replace_all:
            settings.tile_sizes = {}
            settings.tile_order = []
        _apply_settings_dict(settings, settings_dict, id_map)

    notes_count = 0
    raw_notes = payload.get("notes")
    if isinstance(raw_notes, dict):
        ns = ServerNotesStore(store.base_dir)
        for orig_sid, ndata in raw_notes.items():
            if not isinstance(ndata, dict):
                continue
            target_sid = id_map.get(str(orig_sid), str(orig_sid))
            if replace_all:
                ns._save_decrypted(target_sid, ndata)
            else:
                cur = ns.load(target_sid)
                imp_txt = str(ndata.get("notes") or "")
                if imp_txt:
                    if not cur.get("notes"):
                        cur["notes"] = imp_txt
                    elif imp_txt not in cur["notes"]:
                        cur["notes"] = cur["notes"].rstrip() + "\n\n---\n" + imp_txt
                cur_hist = list(cur.get("clipboard_history") or [])
                seen_texts = {h.get("text") for h in cur_hist if h.get("text")}
                for h in ndata.get("clipboard_history") or []:
                    if isinstance(h, dict) and h.get("text") and h["text"] not in seen_texts:
                        cur_hist.append(h)
                        seen_texts.add(h["text"])
                cur["clipboard_history"] = cur_hist[:60]
                if ndata.get("updated_at"):
                    cur["updated_at"] = str(ndata["updated_at"])
                ns._save_decrypted(target_sid, cur)
            notes_count += 1

    alerts_applied = 0
    raw_alerts = payload.get("alerts")
    if isinstance(raw_alerts, dict):
        try:
            from app.services.alerts_engine import AlertConfig, load_alert_config, save_alert_config

            cur_cfg = load_alert_config(store.base_dir, allow_legacy_fallback=False)
            allowed_keys = set(asdict(AlertConfig()).keys())
            filtered = {k: v for k, v in raw_alerts.items() if k in allowed_keys}
            if "selected_server_ids" in filtered and isinstance(filtered["selected_server_ids"], list):
                remapped = _remap_server_ids([str(x) for x in filtered["selected_server_ids"]], id_map)
                if not replace_all:
                    for existing_id in cur_cfg.selected_server_ids:
                        if existing_id not in remapped:
                            remapped.append(existing_id)
                filtered["selected_server_ids"] = remapped
            new_cfg = AlertConfig(**filtered)
            if save_alert_config(new_cfg, store.base_dir):
                alerts_applied = 1
        except Exception:
            alerts_applied = 0

    return {
        "connections": len(imported_conns),
        "notes": notes_count,
        "alerts": alerts_applied,
        "mode_replace": 1 if replace_all else 0,
    }


def import_profile_from_file(
    file_path: Path,
    store: ConnectionStore,
    settings: AppSettings,
    passphrase: str,
    mode: str = "merge",
) -> dict[str, int]:
    """Reads an armored .crdp.txt file and imports the profile."""
    text = Path(file_path).read_text(encoding="utf-8")
    return import_profile_from_text(
        text=text,
        store=store,
        settings=settings,
        passphrase=passphrase,
        mode=mode,
    )
