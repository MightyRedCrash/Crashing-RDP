"""Pure-Python RFB (VNC) 3.3 / 3.7 / 3.8 client for Crashing-RDP.

Supports:
- Security Type 1 (None) and Type 2 (VNC Authentication with DES challenge)
- Pixel format: 32bpp little-endian RGBX (direct QImage.Format_RGB32)
- Encodings: Raw (0), CopyRect (1), RRE (2), Hextile (5), ZRLE (16), DesktopSize (-223)
- Keyboard, pointer, Ctrl+Alt+Del, and clipboard (ClientCutText / ServerCutText)
"""

from __future__ import annotations

from collections import deque
import socket
import struct
import threading
import time
import zlib
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter


# ---------------------------------------------------------------------------
# Minimal pure-Python DES (used exclusively for RFC 6143 VNC Authentication)
# ---------------------------------------------------------------------------

_IP = (
    58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4,
    62, 54, 46, 38, 30, 22, 14, 6, 64, 56, 48, 40, 32, 24, 16, 8,
    57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
    61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7,
)
_FP = (
    40, 8, 48, 16, 56, 24, 64, 32, 39, 7, 47, 15, 55, 23, 63, 31,
    38, 6, 46, 14, 54, 22, 62, 30, 37, 5, 45, 13, 53, 21, 61, 29,
    36, 4, 44, 12, 52, 20, 60, 28, 35, 3, 43, 11, 51, 19, 59, 27,
    34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25,
)
_E = (
    32, 1, 2, 3, 4, 5, 4, 5, 6, 7, 8, 9, 8, 9, 10, 11,
    12, 13, 12, 13, 14, 15, 16, 17, 16, 17, 18, 19, 20, 21, 20, 21,
    22, 23, 24, 25, 24, 25, 26, 27, 28, 29, 28, 29, 30, 31, 32, 1,
)
_P = (
    16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10,
    2, 8, 24, 14, 32, 27, 3, 9, 19, 13, 30, 6, 22, 11, 4, 25,
)
_PC1 = (
    57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18,
    10, 2, 59, 51, 43, 35, 27, 19, 11, 3, 60, 52, 44, 36,
    63, 55, 47, 39, 31, 23, 15, 7, 62, 54, 46, 38, 30, 22,
    14, 6, 61, 53, 45, 37, 29, 21, 13, 5, 28, 20, 12, 4,
)
_PC2 = (
    14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10, 23, 19, 12, 4,
    26, 8, 16, 7, 27, 20, 13, 2, 41, 52, 31, 37, 47, 55, 30, 40,
    51, 45, 33, 48, 44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32,
)
_SHIFTS = (1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1)
_SBOX = (
    (14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7,
     0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
     4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0,
     15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13),
    (15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10,
     3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
     0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15,
     13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9),
    (10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8,
     13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
     13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7,
     1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12),
    (7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15,
     13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
     10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4,
     3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14),
    (2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9,
     14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
     4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14,
     11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3),
    (12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11,
     10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
     9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6,
     4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13),
    (4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1,
     13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
     1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2,
     6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12),
    (13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7,
     1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
     7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8,
     2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11),
)


def _permute(val: int, table: tuple[int, ...], width: int) -> int:
    out = 0
    for pos in table:
        out = (out << 1) | ((val >> (width - pos)) & 1)
    return out


def _des_subkeys(key8: bytes) -> list[int]:
    k64 = int.from_bytes(key8, "big")
    k56 = _permute(k64, _PC1, 64)
    c = (k56 >> 28) & 0xFFFFFFF
    d = k56 & 0xFFFFFFF
    keys: list[int] = []
    for sh in _SHIFTS:
        c = ((c << sh) | (c >> (28 - sh))) & 0xFFFFFFF
        d = ((d << sh) | (d >> (28 - sh))) & 0xFFFFFFF
        keys.append(_permute((c << 28) | d, _PC2, 56))
    return keys


def _des_encrypt_block(key8: bytes, block8: bytes) -> bytes:
    subkeys = _des_subkeys(key8)
    val = _permute(int.from_bytes(block8, "big"), _IP, 64)
    left = (val >> 32) & 0xFFFFFFFF
    right = val & 0xFFFFFFFF
    for sk in subkeys:
        er = _permute(right, _E, 32) ^ sk
        s_out = 0
        for i in range(8):
            chunk = (er >> (42 - 6 * i)) & 0x3F
            row = ((chunk & 0x20) >> 4) | (chunk & 1)
            col = (chunk >> 1) & 0x0F
            s_out = (s_out << 4) | _SBOX[i][(row << 4) | col]
        f_val = _permute(s_out, _P, 32)
        left, right = right, left ^ f_val
    return _permute((right << 32) | left, _FP, 64).to_bytes(8, "big")


def vnc_encrypt_challenge(password: str, challenge: bytes) -> bytes:
    """Encrypts a 16-byte VNC auth challenge using bit-reversed DES key."""
    raw = (password or "").encode("latin-1", errors="replace")[:8].ljust(8, b"\x00")
    key8 = bytes(int(f"{b:08b}"[::-1], 2) for b in raw)
    return _des_encrypt_block(key8, challenge[:8]) + _des_encrypt_block(key8, challenge[8:16])


# ---------------------------------------------------------------------------
# Qt Key -> X11 Keysym mapping
# ---------------------------------------------------------------------------

_QT_KEYSYM_MAP: dict[int, int] = {
    Qt.Key.Key_Backspace: 0xFF08,
    Qt.Key.Key_Tab: 0xFF09,
    Qt.Key.Key_Return: 0xFF0D,
    Qt.Key.Key_Enter: 0xFF0D,
    Qt.Key.Key_Escape: 0xFF1B,
    Qt.Key.Key_Delete: 0xFFFF,
    Qt.Key.Key_Home: 0xFF50,
    Qt.Key.Key_Left: 0xFF51,
    Qt.Key.Key_Up: 0xFF52,
    Qt.Key.Key_Right: 0xFF53,
    Qt.Key.Key_Down: 0xFF54,
    Qt.Key.Key_PageUp: 0xFF55,
    Qt.Key.Key_PageDown: 0xFF56,
    Qt.Key.Key_End: 0xFF57,
    Qt.Key.Key_Insert: 0xFF63,
    Qt.Key.Key_Shift: 0xFFE1,
    Qt.Key.Key_Control: 0xFFE3,
    Qt.Key.Key_Meta: 0xFFE7,
    Qt.Key.Key_Alt: 0xFFE9,
    Qt.Key.Key_AltGr: 0xFE03,
    Qt.Key.Key_CapsLock: 0xFFE5,
    Qt.Key.Key_NumLock: 0xFF7F,
    Qt.Key.Key_ScrollLock: 0xFF14,
    Qt.Key.Key_Print: 0xFF61,
    Qt.Key.Key_Pause: 0xFF13,
    Qt.Key.Key_Menu: 0xFF67,
    Qt.Key.Key_F1: 0xFFBE,
    Qt.Key.Key_F2: 0xFFBF,
    Qt.Key.Key_F3: 0xFFC0,
    Qt.Key.Key_F4: 0xFFC1,
    Qt.Key.Key_F5: 0xFFC2,
    Qt.Key.Key_F6: 0xFFC3,
    Qt.Key.Key_F7: 0xFFC4,
    Qt.Key.Key_F8: 0xFFC5,
    Qt.Key.Key_F9: 0xFFC6,
    Qt.Key.Key_F10: 0xFFC7,
    Qt.Key.Key_F11: 0xFFC8,
    Qt.Key.Key_F12: 0xFFC9,
}


def qt_key_to_keysym(key: int, text: str) -> Optional[int]:
    if key in _QT_KEYSYM_MAP:
        return _QT_KEYSYM_MAP[key]
    if text:
        ch = ord(text[0])
        if 0x20 <= ch <= 0x7E or 0xA0 <= ch <= 0xFF:
            return ch
        if ch >= 0x100:
            return 0x01000000 | ch
    if 0x20 <= key <= 0x7E:
        return key
    return None


# ---------------------------------------------------------------------------
# RFB Client
# ---------------------------------------------------------------------------

class VncClient(QObject):
    """Threaded RFB 3.3/3.7/3.8 client emitting Qt signals for rendering."""

    connected = Signal(int, int, str)
    disconnected = Signal(str)
    framebuffer_resized = Signal(int, int)
    frame_updated = Signal()
    clipboard_received = Signal(str)
    auth_failed = Signal(str)

    def __init__(self, host: str, port: int = 5900, password: str = "", parent=None) -> None:
        super().__init__(parent)
        self.host = host
        self.port = port
        self.password = password

        self._sock: Optional[socket.socket] = None
        self._send_lock = threading.Lock()
        self._fb_lock = threading.Lock()
        self._tx_cond = threading.Condition()
        self._tx_queue: deque[bytes] = deque()
        self._pending_pointer: Optional[bytes] = None
        self._tx_thread: Optional[threading.Thread] = None
        self._last_frame_emit: float = 0.0
        self._frame_emit_interval: float = 0.028  # ~35 fps max
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self.width = 0
        self.height = 0
        self.desktop_name = ""
        self._image: Optional[QImage] = None
        self._zrle_decomp = zlib.decompressobj()
        self._rx_buf = bytearray()
        self._rx_pos = 0

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _start_tx_thread(self) -> None:
        if self._tx_thread is not None:
            return
        self._tx_thread = threading.Thread(target=self._tx_loop, daemon=True)
        self._tx_thread.start()

    def _tx_loop(self) -> None:
        while not self._stop_event.is_set():
            batch: list[bytes] = []
            with self._tx_cond:
                while not self._stop_event.is_set() and not self._tx_queue and self._pending_pointer is None:
                    self._tx_cond.wait(timeout=0.5)
                if self._stop_event.is_set():
                    break
                while self._tx_queue:
                    batch.append(self._tx_queue.popleft())
                if self._pending_pointer is not None:
                    batch.append(self._pending_pointer)
                    self._pending_pointer = None
            for pkt in batch:
                if self._stop_event.is_set():
                    break
                self._send_all(pkt)

    def _enqueue_tx(self, data: bytes, flush_pointer: bool = False) -> None:
        if self._stop_event.is_set():
            return
        with self._tx_cond:
            if flush_pointer and self._pending_pointer is not None:
                self._tx_queue.append(self._pending_pointer)
                self._pending_pointer = None
            if len(self._tx_queue) < 256:
                self._tx_queue.append(data)
            self._tx_cond.notify()

    def stop(self) -> None:
        self._stop_event.set()
        with self._tx_cond:
            self._tx_queue.clear()
            self._pending_pointer = None
            self._tx_cond.notify_all()
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def snapshot_image(self) -> Optional[QImage]:
        with self._fb_lock:
            if self._image is None or self._image.isNull():
                return None
            return self._image.copy()

    # -- Outgoing RFB messages --

    def _send_all(self, data: bytes) -> None:
        sock = self._sock
        if sock is None or self._stop_event.is_set():
            return
        with self._send_lock:
            try:
                sock.sendall(data)
            except OSError:
                pass

    def request_update(self, incremental: bool = True) -> None:
        if self.width <= 0 or self.height <= 0:
            return
        pkt = struct.pack(
            "!BBHHHH",
            3,  # FramebufferUpdateRequest
            1 if incremental else 0,
            0,
            0,
            self.width,
            self.height,
        )
        self._enqueue_tx(pkt)

    def send_key_event(self, keysym: int, down: bool) -> None:
        pkt = struct.pack("!BBxxI", 4, 1 if down else 0, keysym & 0xFFFFFFFF)
        self._enqueue_tx(pkt, flush_pointer=True)

    def send_pointer_event(self, x: int, y: int, button_mask: int) -> None:
        cx = max(0, min(max(0, self.width - 1), int(x)))
        cy = max(0, min(max(0, self.height - 1), int(y)))
        mask = button_mask & 0xFF
        pkt = struct.pack("!BBHH", 5, mask, cx, cy)
        if mask == 0:
            if self._stop_event.is_set():
                return
            with self._tx_cond:
                self._pending_pointer = pkt
                self._tx_cond.notify()
        else:
            self._enqueue_tx(pkt, flush_pointer=True)

    def send_ctrl_alt_del(self) -> None:
        for ks in (0xFFE3, 0xFFE9, 0xFFFF):  # Ctrl, Alt, Delete
            self.send_key_event(ks, True)
        for ks in (0xFFFF, 0xFFE9, 0xFFE3):
            self.send_key_event(ks, False)

    def send_cut_text(self, text: str) -> None:
        raw = (text or "").encode("latin-1", errors="replace")
        pkt = struct.pack("!BxxxI", 6, len(raw)) + raw
        self._enqueue_tx(pkt)

    # -- Socket helpers --

    def _recv_exact(self, n: int) -> bytes:
        assert self._sock is not None
        if n <= 0:
            return b""
        buf = self._rx_buf
        pos = self._rx_pos
        avail = len(buf) - pos
        if avail >= n:
            data = bytes(buf[pos:pos + n])
            pos += n
            if pos >= len(buf):
                buf.clear()
                self._rx_pos = 0
            else:
                self._rx_pos = pos
            return data

        out = bytearray(buf[pos:])
        buf.clear()
        self._rx_pos = 0
        while len(out) < n:
            if self._stop_event.is_set():
                raise ConnectionAbortedError("Stopped")
            need = n - len(out)
            try:
                chunk = self._sock.recv(max(65536, need))
            except socket.timeout:
                continue
            if not chunk:
                raise ConnectionResetError("El servidor cerró la conexión VNC.")
            if len(chunk) <= need:
                out.extend(chunk)
            else:
                out.extend(chunk[:need])
                buf.extend(chunk[need:])
        return bytes(out)

    # -- Main protocol loop --

    def _run(self) -> None:
        reason = "Sesión VNC finalizada."
        try:
            self._sock = socket.create_connection((self.host, int(self.port or 5900)), timeout=12.0)
            self._sock.settimeout(2.0)
            self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            try:
                self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            except OSError:
                pass

            # 1. ProtocolVersion handshake
            ver = self._recv_exact(12)
            if not ver.startswith(b"RFB "):
                raise ValueError("El servidor no respondió con protocolo RFB/VNC válido.")
            try:
                major = int(ver[4:7])
                minor = int(ver[8:11])
            except ValueError:
                major, minor = 3, 8
            if major == 3 and minor >= 8:
                proto_minor = 8
                self._send_all(b"RFB 003.008\n")
            elif major == 3 and minor == 7:
                proto_minor = 7
                self._send_all(b"RFB 003.007\n")
            else:
                proto_minor = 3
                self._send_all(b"RFB 003.003\n")

            # 2. Security handshake
            if proto_minor >= 7:
                n_types = self._recv_exact(1)[0]
                if n_types == 0:
                    err_len = struct.unpack("!I", self._recv_exact(4))[0]
                    err_msg = self._recv_exact(err_len).decode("utf-8", errors="replace")
                    raise RuntimeError(err_msg or "El servidor VNC rechazó la conexión.")
                sec_types = list(self._recv_exact(n_types))
                if 2 in sec_types and self.password:
                    chosen = 2
                elif 1 in sec_types:
                    chosen = 1
                elif 2 in sec_types:
                    chosen = 2
                else:
                    raise RuntimeError(
                        f"Tipo de seguridad VNC no soportado ({sec_types}). Se requiere None (1) o VNC Auth (2)."
                    )
                self._send_all(bytes([chosen]))
            else:
                chosen = struct.unpack("!I", self._recv_exact(4))[0]
                if chosen == 0:
                    err_len = struct.unpack("!I", self._recv_exact(4))[0]
                    err_msg = self._recv_exact(err_len).decode("utf-8", errors="replace")
                    raise RuntimeError(err_msg or "El servidor VNC rechazó la conexión.")
                if chosen not in (1, 2):
                    raise RuntimeError(f"Tipo de seguridad VNC 3.3 no soportado: {chosen}.")

            if chosen == 2:
                challenge = self._recv_exact(16)
                self._send_all(vnc_encrypt_challenge(self.password, challenge))

            if proto_minor >= 8 or chosen == 2:
                sec_res = struct.unpack("!I", self._recv_exact(4))[0]
                if sec_res != 0:
                    err_msg = "Autenticación VNC fallida. Verificá la clave."
                    if proto_minor >= 8:
                        try:
                            self._sock.settimeout(1.5)
                            err_len = struct.unpack("!I", self._recv_exact(4))[0]
                            if 0 < err_len < 1024:
                                err_msg = self._recv_exact(err_len).decode("utf-8", errors="replace")
                        except Exception:
                            pass
                        finally:
                            self._sock.settimeout(None)
                    self.auth_failed.emit(err_msg)
                    reason = err_msg
                    return

            # 3. ClientInit (shared=1) + ServerInit
            self._send_all(b"\x01")
            srv_init = self._recv_exact(24)
            w, h = struct.unpack("!HH", srv_init[:4])
            name_len = struct.unpack("!I", srv_init[20:24])[0]
            self.desktop_name = self._recv_exact(name_len).decode("utf-8", errors="replace") if name_len else ""
            self._resize_framebuffer(max(1, w), max(1, h))

            # 4. SetPixelFormat: 32bpp, depth 24, little-endian RGBX (QImage.Format_RGB32)
            pf = struct.pack(
                "!BBBBHHHBBBxxx",
                32,  # bits-per-pixel
                24,  # depth
                0,   # big-endian-flag (little endian)
                1,   # true-colour-flag
                255, 255, 255,  # red/green/blue max
                16, 8, 0,       # red/green/blue shift -> 0x00RRGGBB
            )
            self._send_all(b"\x00\x00\x00\x00" + pf)

            # 5. SetEncodings: ZRLE(16), Hextile(5), RRE(2), CopyRect(1), Raw(0), DesktopSize(-223)
            encs = (16, 5, 2, 1, 0, -223)
            self._send_all(struct.pack("!BxH", 2, len(encs)) + struct.pack(f"!{len(encs)}i", *encs))

            self._start_tx_thread()
            self.connected.emit(self.width, self.height, self.desktop_name)
            self.request_update(incremental=False)

            # 6. Server-to-client message loop
            while not self._stop_event.is_set():
                msg_type = self._recv_exact(1)[0]
                if msg_type == 0:  # FramebufferUpdate
                    self._handle_framebuffer_update()
                elif msg_type == 1:  # SetColourMapEntries
                    _ = self._recv_exact(1)
                    _first, n_cols = struct.unpack("!HH", self._recv_exact(4))
                    self._recv_exact(n_cols * 6)
                elif msg_type == 2:  # Bell
                    pass
                elif msg_type == 3:  # ServerCutText
                    self._recv_exact(3)
                    tlen = struct.unpack("!I", self._recv_exact(4))[0]
                    txt = self._recv_exact(tlen).decode("latin-1", errors="replace")
                    self.clipboard_received.emit(txt)
                else:
                    raise ValueError(f"Mensaje RFB desconocido: {msg_type}")

        except ConnectionAbortedError:
            reason = "Desconectado por el usuario."
        except TimeoutError:
            reason = f"Tiempo de espera agotado conectando a {self.host}:{self.port}."
        except OSError as exc:
            if not self._stop_event.is_set():
                reason = f"Error de conexión VNC: {exc}"
            else:
                reason = "Desconectado por el usuario."
        except Exception as exc:
            reason = str(exc)
        finally:
            self._stop_event.set()
            with self._tx_cond:
                self._tx_queue.clear()
                self._pending_pointer = None
                self._tx_cond.notify_all()
            self._rx_buf.clear()
            self._rx_pos = 0
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
                self._sock = None
            self.disconnected.emit(reason)

    def _resize_framebuffer(self, w: int, h: int) -> None:
        with self._fb_lock:
            self.width = w
            self.height = h
            img = QImage(w, h, QImage.Format.Format_RGB32)
            img.fill(QColor(15, 20, 30))
            self._image = img

    def _handle_framebuffer_update(self) -> None:
        _ = self._recv_exact(1)
        n_rects = struct.unpack("!H", self._recv_exact(2))[0]
        for _ in range(n_rects):
            x, y, w, h, enc = struct.unpack("!HHHHi", self._recv_exact(12))
            if enc == -223:  # DesktopSize
                self._resize_framebuffer(max(1, w), max(1, h))
                self.framebuffer_resized.emit(self.width, self.height)
            elif enc == 0:  # Raw
                raw = self._recv_exact(w * h * 4)
                self._blit_raw(x, y, w, h, raw)
            elif enc == 1:  # CopyRect
                sx, sy = struct.unpack("!HH", self._recv_exact(4))
                self._copy_rect(sx, sy, x, y, w, h)
            elif enc == 2:  # RRE
                self._decode_rre(x, y, w, h)
            elif enc == 5:  # Hextile
                self._decode_hextile(x, y, w, h)
            elif enc == 16:  # ZRLE
                self._decode_zrle(x, y, w, h)
            else:
                raise ValueError(f"Encoding VNC no soportado: {enc}")

        now_m = time.monotonic()
        if now_m - self._last_frame_emit >= self._frame_emit_interval:
            self._last_frame_emit = now_m
            self.frame_updated.emit()
        self.request_update(incremental=True)

    def _blit_raw(self, x: int, y: int, w: int, h: int, raw: bytes) -> None:
        if w <= 0 or h <= 0:
            return
        patch = QImage(raw, w, h, w * 4, QImage.Format.Format_RGB32)
        with self._fb_lock:
            if self._image is None:
                return
            p = QPainter(self._image)
            p.drawImage(x, y, patch)
            p.end()

    def _copy_rect(self, sx: int, sy: int, dx: int, dy: int, w: int, h: int) -> None:
        with self._fb_lock:
            if self._image is None:
                return
            region = self._image.copy(sx, sy, w, h)
            p = QPainter(self._image)
            p.drawImage(dx, dy, region)
            p.end()

    def _decode_rre(self, x: int, y: int, w: int, h: int) -> None:
        n_sub = struct.unpack("!I", self._recv_exact(4))[0]
        bg = self._rgbx_to_qcolor(self._recv_exact(4))
        with self._fb_lock:
            if self._image is None:
                return
            p = QPainter(self._image)
            p.fillRect(x, y, w, h, bg)
            for _ in range(n_sub):
                col = self._rgbx_to_qcolor(self._recv_exact(4))
                rx, ry, rw, rh = struct.unpack("!HHHH", self._recv_exact(8))
                p.fillRect(x + rx, y + ry, rw, rh, col)
            p.end()

    def _decode_hextile(self, x: int, y: int, w: int, h: int) -> None:
        bg = QColor(0, 0, 0)
        fg = QColor(255, 255, 255)
        with self._fb_lock:
            if self._image is None:
                return
            p = QPainter(self._image)
            for ty in range(y, y + h, 16):
                th = min(16, y + h - ty)
                for tx in range(x, x + w, 16):
                    tw = min(16, x + w - tx)
                    flags = self._recv_exact(1)[0]
                    if flags & 1:  # Raw
                        raw = self._recv_exact(tw * th * 4)
                        patch = QImage(raw, tw, th, tw * 4, QImage.Format.Format_RGB32)
                        p.drawImage(tx, ty, patch)
                        continue
                    if flags & 2:  # BackgroundSpecified
                        bg = self._rgbx_to_qcolor(self._recv_exact(4))
                    p.fillRect(tx, ty, tw, th, bg)
                    if flags & 4:  # ForegroundSpecified
                        fg = self._rgbx_to_qcolor(self._recv_exact(4))
                    if flags & 8:  # AnySubrects
                        n_sub = self._recv_exact(1)[0]
                        colored = bool(flags & 16)
                        for _ in range(n_sub):
                            col = self._rgbx_to_qcolor(self._recv_exact(4)) if colored else fg
                            xy_b, wh_b = self._recv_exact(2)
                            sx = (xy_b >> 4) & 0x0F
                            sy = xy_b & 0x0F
                            sw = ((wh_b >> 4) & 0x0F) + 1
                            sh = (wh_b & 0x0F) + 1
                            p.fillRect(tx + sx, ty + sy, sw, sh, col)
            p.end()

    def _decode_zrle(self, x: int, y: int, w: int, h: int) -> None:
        zlen = struct.unpack("!I", self._recv_exact(4))[0]
        data = self._zrle_decomp.decompress(self._recv_exact(zlen))
        pos = 0
        with self._fb_lock:
            if self._image is None:
                return
            p = QPainter(self._image)
            for ty in range(y, y + h, 64):
                th = min(64, y + h - ty)
                for tx in range(x, x + w, 64):
                    tw = min(64, x + w - tx)
                    sub = data[pos]
                    pos += 1
                    if sub == 0:  # Raw CPIXEL (3 bytes per pixel)
                        nbytes = tw * th * 3
                        raw_cp = data[pos:pos + nbytes]
                        pos += nbytes
                        img = self._cpixel_to_qimage(raw_cp, tw, th)
                        p.drawImage(tx, ty, img)
                    elif sub == 1:  # Solid tile
                        col = self._cpixel_to_qcolor(data[pos:pos + 3])
                        pos += 3
                        p.fillRect(tx, ty, tw, th, col)
                    elif 2 <= sub <= 16:  # Packed palette
                        pal_size = sub
                        pal = [self._cpixel_to_rgb32(data[pos + i * 3:pos + (i + 1) * 3]) for i in range(pal_size)]
                        pos += pal_size * 3
                        bits = 1 if pal_size == 2 else (2 if pal_size <= 4 else 4)
                        mask = (1 << bits) - 1
                        row_bytes = (tw * bits + 7) // 8
                        buf = bytearray(tw * th * 4)
                        out_i = 0
                        for row in range(th):
                            r_off = pos + row * row_bytes
                            for col_i in range(tw):
                                b_idx = (col_i * bits) // 8
                                shift = 8 - bits - ((col_i * bits) % 8)
                                idx = (data[r_off + b_idx] >> shift) & mask
                                struct.pack_into("<I", buf, out_i, pal[idx])
                                out_i += 4
                        pos += th * row_bytes
                        p.drawImage(tx, ty, QImage(bytes(buf), tw, th, tw * 4, QImage.Format.Format_RGB32))
                    elif sub == 128:  # Plain RLE
                        buf = bytearray(tw * th * 4)
                        total = tw * th
                        filled = 0
                        while filled < total:
                            px = self._cpixel_to_rgb32_bytes(data[pos:pos + 3])
                            pos += 3
                            run = 1
                            while True:
                                b = data[pos]
                                pos += 1
                                run += b
                                if b != 255:
                                    break
                            take = min(run, total - filled)
                            if take > 0:
                                off = filled * 4
                                buf[off:off + take * 4] = px * take
                                filled += take
                        p.drawImage(tx, ty, QImage(bytes(buf), tw, th, tw * 4, QImage.Format.Format_RGB32))
                    elif 130 <= sub <= 255:  # Palette RLE
                        pal_size = sub - 128
                        pal = [self._cpixel_to_rgb32_bytes(data[pos + i * 3:pos + (i + 1) * 3]) for i in range(pal_size)]
                        pos += pal_size * 3
                        buf = bytearray(tw * th * 4)
                        total = tw * th
                        filled = 0
                        while filled < total:
                            idx_b = data[pos]
                            pos += 1
                            px = pal[idx_b & 0x7F]
                            if idx_b & 0x80:
                                run = 1
                                while True:
                                    b = data[pos]
                                    pos += 1
                                    run += b
                                    if b != 255:
                                        break
                            else:
                                run = 1
                            take = min(run, total - filled)
                            if take > 0:
                                off = filled * 4
                                buf[off:off + take * 4] = px * take
                                filled += take
                        p.drawImage(tx, ty, QImage(bytes(buf), tw, th, tw * 4, QImage.Format.Format_RGB32))
                    else:
                        raise ValueError(f"Subencoding ZRLE no soportado: {sub}")
            p.end()

    @staticmethod
    def _rgbx_to_qcolor(b4: bytes) -> QColor:
        return QColor(b4[2], b4[1], b4[0])

    @staticmethod
    def _cpixel_to_qcolor(b3: bytes) -> QColor:
        return QColor(b3[2], b3[1], b3[0])

    @staticmethod
    def _cpixel_to_rgb32(b3: bytes) -> int:
        return 0xFF000000 | (b3[2] << 16) | (b3[1] << 8) | b3[0]

    @staticmethod
    def _cpixel_to_rgb32_bytes(b3: bytes) -> bytes:
        return bytes((b3[0], b3[1], b3[2], 0xFF))

    @staticmethod
    def _cpixel_to_qimage(raw_cp: bytes, w: int, h: int) -> QImage:
        count = w * h
        buf = bytearray(count * 4)
        buf[0::4] = raw_cp[0:count * 3:3]
        buf[1::4] = raw_cp[1:count * 3:3]
        buf[2::4] = raw_cp[2:count * 3:3]
        buf[3::4] = b"\xff" * count
        return QImage(bytes(buf), w, h, w * 4, QImage.Format.Format_RGB32)
