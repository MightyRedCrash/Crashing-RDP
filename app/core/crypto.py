"""Cross-platform credential encryption helper.

- Windows: uses native Windows DPAPI (CryptProtectData / CryptUnprotectData) scoped to CurrentUser.
- macOS / Linux: uses pure-stdlib authenticated encryption (SHA-256 CTR + HMAC-SHA256)
  keyed by a per-user 256-bit master key stored in macOS Keychain (when available) or
  a strict 0600 keyfile inside the user's config directory.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import subprocess
import sys

_IS_WINDOWS = sys.platform == "win32"
_IS_MACOS = sys.platform == "darwin"
_ENTROPY_BYTES = b"Crashing-RDP::CredentialVault::v1"

if _IS_WINDOWS:
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32
    _CRYPTPROTECT_UI_FORBIDDEN = 0x01

    def _make_blob(data: bytes) -> tuple[_DATA_BLOB, ctypes.Array]:
        buf = ctypes.create_string_buffer(data, len(data))
        blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        return blob, buf


def _posix_key_file() -> Path:
    if _IS_MACOS:
        base = Path.home() / "Library" / "Application Support" / "Crashing-RDP"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = (Path(xdg) if xdg else (Path.home() / ".config")) / "crashing-rdp"
    try:
        base.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(base, 0o700)
        except OSError:
            pass
        return base / ".vault.key"
    except OSError:
        from app.core.paths import app_data_dir

        return app_data_dir() / ".vault.key"


def _macos_keychain_get() -> bytes | None:
    if not _IS_MACOS:
        return None
    try:
        proc = subprocess.run(
            ["security", "find-generic-password", "-s", "Crashing-RDP-Vault", "-a", "master", "-w"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            raw = base64.b64decode(proc.stdout.strip())
            if len(raw) == 32:
                return raw
    except Exception:
        pass
    return None


def _macos_keychain_set(key: bytes) -> bool:
    if not _IS_MACOS:
        return False
    try:
        encoded = base64.b64encode(key).decode("ascii")
        proc = subprocess.run(
            [
                "security",
                "add-generic-password",
                "-U",
                "-s",
                "Crashing-RDP-Vault",
                "-a",
                "master",
                "-w",
                encoded,
            ],
            capture_output=True,
            text=True,
            timeout=4,
        )
        return proc.returncode == 0
    except Exception:
        return False


def _get_or_create_vault_key() -> bytes:
    """Returns a stable 32-byte per-user key for Linux/macOS vault1 encryption."""
    if _IS_MACOS:
        kc = _macos_keychain_get()
        if kc is not None:
            return kc

    key_file = _posix_key_file()
    if key_file.exists():
        try:
            raw = base64.b64decode(key_file.read_text(encoding="ascii").strip())
            if len(raw) == 32:
                return raw
        except Exception:
            pass

    key = secrets.token_bytes(32)
    if _IS_MACOS and _macos_keychain_set(key):
        return key

    encoded = base64.b64encode(key).decode("ascii")
    try:
        fd = os.open(str(key_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(encoded)
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
    except OSError:
        key_file.write_text(encoded, encoding="ascii")
    return key


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _vault_encrypt(plaintext: str) -> str:
    master = _get_or_create_vault_key()
    nonce = secrets.token_bytes(16)
    enc_key = hashlib.pbkdf2_hmac("sha256", master, nonce + _ENTROPY_BYTES, 12_000, dklen=32)
    mac_key = hashlib.sha256(enc_key + b"::mac").digest()
    raw = plaintext.encode("utf-8")
    stream = _keystream(enc_key, nonce, len(raw))
    ct = bytes(a ^ b for a, b in zip(raw, stream))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    return "vault1:" + base64.b64encode(nonce + ct + tag).decode("ascii")


def _vault_decrypt(token: str) -> str:
    try:
        blob = base64.b64decode(token[7:])
        if len(blob) < 16 + 32:
            return ""
        nonce = blob[:16]
        tag = blob[-32:]
        ct = blob[16:-32]
        master = _get_or_create_vault_key()
        enc_key = hashlib.pbkdf2_hmac("sha256", master, nonce + _ENTROPY_BYTES, 12_000, dklen=32)
        mac_key = hashlib.sha256(enc_key + b"::mac").digest()
        expected = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            return ""
        stream = _keystream(enc_key, nonce, len(ct))
        raw = bytes(a ^ b for a, b in zip(ct, stream))
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return ""


def encrypt_secret(plaintext: str) -> str:
    """Encrypts a UTF-8 string (DPAPI on Windows, vault1 on Linux/macOS)."""
    if not plaintext:
        return ""

    if not _IS_WINDOWS:
        return _vault_encrypt(plaintext)

    raw = plaintext.encode("utf-8")
    in_blob, _in_buf = _make_blob(raw)
    entropy_blob, _ent_buf = _make_blob(_ENTROPY_BYTES)
    out_blob = _DATA_BLOB()

    ok = _crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "Crashing-RDP Credential",
        ctypes.byref(entropy_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError(f"DPAPI CryptProtectData failed (error {ctypes.get_last_error()})")

    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
    finally:
        _kernel32.LocalFree(out_blob.pbData)


def decrypt_secret(token: str) -> str:
    """Decrypts a DPAPI or vault1 token back into a UTF-8 string."""
    if not token:
        return ""

    if token.startswith("vault1:"):
        return _vault_decrypt(token)

    if token.startswith("dpapi:"):
        if not _IS_WINDOWS:
            # Windows DPAPI blobs cannot be decrypted on Linux/macOS; return empty cleanly
            return ""

        raw = base64.b64decode(token[6:])
        in_blob, _in_buf = _make_blob(raw)
        entropy_blob, _ent_buf = _make_blob(_ENTROPY_BYTES)
        out_blob = _DATA_BLOB()

        ok = _crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(entropy_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            return ""

        try:
            decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return decrypted.decode("utf-8", errors="replace")
        finally:
            _kernel32.LocalFree(out_blob.pbData)

    return token
